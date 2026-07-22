from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal, cast
from urllib.parse import urlsplit

import sqlalchemy as sa
import yaml
from pydantic import Field, model_validator
from pypdf import PdfReader
from sqlalchemy import Engine

from nope.ats import FillBinding, FrozenFillPlan
from nope.browser import (
    BrowserManager,
    BrowserSafetyError,
    InMemoryFrozenPackageStore,
    NativePlaywrightSessionFactory,
)
from nope.config.settings import NoPeSettings
from nope.contracts.base import ContractModel, JsonPayload
from nope.contracts.enums import ApplicationState, ATSKind, ReleaseState, RuntimeMode
from nope.contracts.forms import FieldMapping, FormMap
from nope.contracts.gateway import (
    FillFormRequest,
    InspectFormRequest,
    ModelRequest,
    OpenFormRequest,
)
from nope.contracts.jobs import CanonicalJob, Company
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.contracts.writing import ProposedResponse
from nope.discovery.models import RawJobSnapshot
from nope.parsing import parser_for
from nope.persistence.browser_sink import SqliteBrowserFailureSink
from nope.persistence.models import (
    ApplicationRecord,
    BrowserRunRecord,
    JobSnapshotRecord,
    ModelCallRecord,
    RunRecord,
)
from nope.persistence.schema_v1 import (
    application_questions,
    application_responses,
    applications,
    browser_runs,
    guardrail_evaluations,
    runs,
)
from nope.persistence.uow import UnitOfWork
from nope.providers.model import AzureCompatibleModelGateway
from nope.runtime.engine import RuntimeStateEngine
from nope.runtime.hashing import sha256_contract
from nope.runtime.package_freezer import freeze_application_package


class ShadowJobSeed(ContractModel):
    seed_id: str
    ats_kind: ATSKind
    url: str
    company_name: str
    role_title: str
    location: str

    @model_validator(mode="after")
    def supported_public_ats(self) -> ShadowJobSeed:
        allowed_hosts = {
            ATSKind.GREENHOUSE: {"boards.greenhouse.io", "job-boards.greenhouse.io"},
            ATSKind.LEVER: {"jobs.lever.co"},
            ATSKind.ASHBY: {"jobs.ashbyhq.com"},
        }
        hostname = (urlsplit(self.url).hostname or "").casefold()
        if self.ats_kind not in allowed_hosts or hostname not in allowed_hosts[self.ats_kind]:
            raise ValueError("shadow seeds must target an exact supported public ATS hostname")
        return self


class ShadowBatchManifest(ContractModel):
    version: Literal[1] = 1
    jobs: tuple[ShadowJobSeed, ...] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def unique_jobs(self) -> ShadowBatchManifest:
        if len({job.seed_id for job in self.jobs}) != len(self.jobs):
            raise ValueError("shadow seed IDs must be unique")
        if len({job.url for job in self.jobs}) != len(self.jobs):
            raise ValueError("shadow job URLs must be unique")
        return self

    @classmethod
    def load(cls, path: Path) -> ShadowBatchManifest:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            return cls.model_validate(payload)
        jobs: list[ShadowJobSeed] = []
        for raw_job in payload["jobs"]:
            if not isinstance(raw_job, dict):
                return cls.model_validate(payload)
            raw_ats_kind = raw_job.get("ats_kind")
            if not isinstance(raw_ats_kind, str):
                return cls.model_validate(payload)
            jobs.append(
                ShadowJobSeed.model_validate({**raw_job, "ats_kind": ATSKind(raw_ats_kind)})
            )
        return cls(version=payload.get("version", 1), jobs=tuple(jobs))


class ShadowFitAssessment(ContractModel):
    active_role: bool
    india_eligible: bool
    student_eligible: bool
    fit_score: float = Field(ge=0, le=1)
    fit_reasons: tuple[str, ...] = Field(max_length=4)
    evidence_gaps: tuple[str, ...] = Field(max_length=4)
    recommendation: Literal["proceed", "skip"]


class ShadowJobResult(ContractModel):
    seed_id: str
    company_name: str
    role_title: str
    ats_kind: ATSKind
    status: str
    role_active: bool | None
    fit_score: float | None
    captcha_detected: bool | None
    login_required: bool | None
    question_count: int
    unknown_required_count: int
    fill_attempt_count: int
    filled_count: int
    error_code: str | None


class ShadowBatchResult(ContractModel):
    run_id: str
    database_url: str
    output_path: str
    deployment: str
    job_count: int
    model_call_count: int
    model_input_tokens: int
    model_output_tokens: int
    estimated_cost_usd: Decimal
    pricing_configured: bool
    submission_enabled: Literal[False] = False
    submit_attempt_count: Literal[0] = 0
    jobs: tuple[ShadowJobResult, ...]


@dataclass(frozen=True, slots=True)
class ShadowBatchOptions:
    endpoint: str
    deployment: str
    resume_path: Path
    output_path: Path
    database_url: str
    concurrency: int
    reasoning_effort: str
    input_cost_per_million_usd: Decimal
    output_cost_per_million_usd: Decimal


@dataclass(frozen=True, slots=True)
class _SeededJob:
    seed: ShadowJobSeed
    job: CanonicalJob
    application_id: str


@dataclass(frozen=True, slots=True)
class _Inventory:
    seeded: _SeededJob
    form_map: FormMap | None
    page_text: str
    role_active: bool | None
    captcha_detected: bool | None
    login_required: bool | None
    error_code: str | None


@dataclass(frozen=True, slots=True)
class _Assessed:
    inventory: _Inventory
    assessment: ShadowFitAssessment | None
    model_error: str | None


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


async def execute_shadow_batch(
    *,
    engine: Engine,
    settings: NoPeSettings,
    manifest: ShadowBatchManifest,
    options: ShadowBatchOptions,
    model_gateway: AzureCompatibleModelGateway,
    run_id: str,
    release: RunRelease,
) -> ShadowBatchResult:
    """Inspect, assess, and shadow-fill a bounded batch without any submit capability."""

    if settings.submission_enabled or settings.app_mode != RuntimeMode.SHADOW.value:
        raise ValueError("shadow batch requires submit-disabled shadow settings")
    if not 1 <= options.concurrency <= min(6, settings.runtime.browser_workers):
        raise ValueError("shadow batch concurrency exceeds the configured browser cap")

    options.output_path.mkdir(parents=True, mode=0o700, exist_ok=True)
    options.output_path.chmod(0o700)
    resume_sha256, resume_text = _read_resume(options.resume_path)
    if resume_sha256 != release.hashes.resume_sha256:
        raise ValueError("resume hash differs from the shadow release")

    seeded_jobs = _seed_ledger(
        engine=engine,
        manifest=manifest,
        release=release,
        run_id=run_id,
        resume_sha256=resume_sha256,
        settings=settings,
    )
    capabilities = settings.capabilities(run_id=run_id, release=release, attended=True)
    package_store = InMemoryFrozenPackageStore()
    session_factory = NativePlaywrightSessionFactory(headless=True)
    browser = BrowserManager(
        session_factory=session_factory,
        package_store=package_store,
        failure_sink=SqliteBrowserFailureSink(engine),
        clock=_SystemClock(),
        policy_sha256=release.hashes.config_sha256,
    )
    browser_semaphore = asyncio.Semaphore(options.concurrency)
    model_semaphore = asyncio.Semaphore(min(6, len(seeded_jobs)))
    try:
        inventories = tuple(
            await asyncio.gather(
                *(
                    _inventory_one(
                        engine=engine,
                        browser=browser,
                        semaphore=browser_semaphore,
                        seeded=seeded,
                        capabilities=capabilities,
                    )
                    for seeded in seeded_jobs
                )
            )
        )
        assessed = tuple(
            await asyncio.gather(
                *(
                    _assess_one(
                        engine=engine,
                        gateway=model_gateway,
                        semaphore=model_semaphore,
                        inventory=inventory,
                        resume_text=resume_text,
                        run_id=run_id,
                        deployment=options.deployment,
                        settings=settings,
                        capabilities=capabilities,
                    )
                    for inventory in inventories
                )
            )
        )
        results = tuple(
            await asyncio.gather(
                *(
                    _complete_one(
                        engine=engine,
                        browser=browser,
                        package_store=package_store,
                        semaphore=browser_semaphore,
                        item=item,
                        settings=settings,
                        release=release,
                        resume_path=options.resume_path,
                        capabilities=capabilities,
                        output_path=options.output_path,
                        run_id=run_id,
                    )
                    for item in assessed
                )
            )
        )
    finally:
        await session_factory.close()

    model_records = _model_totals(engine, run_id)
    failure_path = options.output_path / "failed-responses.json"
    _write_private_json(failure_path, _failure_payload(engine, run_id))
    result = ShadowBatchResult(
        run_id=run_id,
        database_url=options.database_url,
        output_path=str(options.output_path),
        deployment=options.deployment,
        job_count=len(results),
        model_call_count=model_records[0],
        model_input_tokens=model_records[1],
        model_output_tokens=model_records[2],
        estimated_cost_usd=Decimal(model_records[3]) / Decimal(1_000_000),
        pricing_configured=bool(
            options.input_cost_per_million_usd or options.output_cost_per_million_usd
        ),
        jobs=results,
    )
    _write_private_json(options.output_path / "summary.json", result.model_dump(mode="json"))
    with UnitOfWork(engine, run_id=run_id) as ledger:
        ledger.finish_run(
            run_id,
            ended_at=datetime.now(UTC),
            result="shadow_complete",
            counters={
                "jobs": len(results),
                "model_calls": model_records[0],
                "submit_attempts": 0,
            },
        )
    return result


def build_shadow_release(
    *, settings: NoPeSettings, resume_path: Path, manifest: ShadowBatchManifest
) -> RunRelease:
    resume_sha256, resume_text = _read_resume(resume_path)
    hashes = ReleaseHashes(
        config_sha256=settings.sha256(),
        dossier_sha256=hashlib.sha256(resume_text.encode()).hexdigest(),
        resume_sha256=resume_sha256,
        prompts_sha256=sha256_contract({"prompt": "shadow_fit_v1.1"}),
        code_contract_sha256=sha256_contract({"runtime": "shadow_batch_v1.1"}),
    )
    release_id = f"shadow-release-{uuid.uuid4().hex}"
    return RunRelease(
        release_id=release_id,
        version=int(time.time_ns()),
        state=ReleaseState.DRAFT,
        hashes=hashes,
        release_sha256=sha256_contract(
            {"release_id": release_id, "hashes": hashes, "manifest": manifest}
        ),
    )


def _seed_ledger(
    *,
    engine: Engine,
    manifest: ShadowBatchManifest,
    release: RunRelease,
    run_id: str,
    resume_sha256: str,
    settings: NoPeSettings,
) -> tuple[_SeededJob, ...]:
    now = datetime.now(UTC)
    capabilities = settings.capabilities(run_id=run_id, release=release, attended=True)
    with UnitOfWork(engine, run_id=run_id) as ledger:
        ledger.insert_release(release)
        ledger.insert_run(
            RunRecord(
                run_id=run_id,
                mode=RuntimeMode.SHADOW,
                release_id=release.release_id,
                started_at=now,
                settings_sha256=settings.sha256(),
                process_id=os.getpid(),
                provider_config={"model": "azure", "web": "fixture", "submission": "disabled"},
                capabilities=capabilities.model_dump(mode="json"),
            )
        )

    seeded: list[_SeededJob] = []
    for seed in manifest.jobs:
        raw_payload = _raw_job_payload(seed)
        raw = RawJobSnapshot.from_text(
            source_url=seed.url,
            ats_hint=seed.ats_kind,
            retrieved_at=now,
            content_type="application/json",
            raw_content=json.dumps(raw_payload, sort_keys=True),
        )
        parsed = parser_for(seed.ats_kind).parse(raw, company_hint=seed.company_name)
        if parsed.job is None:
            raise ValueError(f"operator seed could not be normalized: {seed.seed_id}")
        job = parsed.job
        application_id = f"application-{sha256_contract({'run': run_id, 'job': job.job_id})[:24]}"
        with UnitOfWork(engine, run_id=run_id) as ledger:
            ledger.upsert_company(
                Company(
                    company_id=job.company_id,
                    canonical_name=job.company_name,
                ),
                recorded_at=now,
            )
            ledger.insert_job(job, observed_at=now)
            ledger.record_job_snapshot(
                JobSnapshotRecord(
                    snapshot_id=raw.snapshot_id,
                    job_id=job.job_id,
                    source_url=seed.url,
                    retrieved_at=now,
                    content_sha256=raw.content_sha256,
                    parsed_payload=cast(dict[str, object], parsed.parsed_payload or {}),
                )
            )
            ledger.create_application(
                ApplicationRecord(
                    application_id=application_id,
                    job_id=job.job_id,
                    release_id=release.release_id,
                    current_state=ApplicationState.DISCOVERED,
                    resume_sha256=resume_sha256,
                    policy_sha256=release.hashes.config_sha256,
                    idempotency_key=sha256_contract(
                        {"job_id": job.job_id, "release_id": release.release_id}
                    ),
                    created_at=now,
                    updated_at=now,
                    last_transition_at=now,
                )
            )
        _advance(
            engine,
            run_id,
            application_id,
            (ApplicationState.PARSED, ApplicationState.FILTERED, ApplicationState.RESEARCHED),
        )
        seeded.append(_SeededJob(seed=seed, job=job, application_id=application_id))
    return tuple(seeded)


async def _inventory_one(
    *,
    engine: Engine,
    browser: BrowserManager,
    semaphore: asyncio.Semaphore,
    seeded: _SeededJob,
    capabilities: object,
) -> _Inventory:
    from nope.contracts.runtime import RuntimeCapabilities

    typed_capabilities = cast(RuntimeCapabilities, capabilities)
    async with semaphore:
        browser_run_id = f"inventory-{uuid.uuid4().hex}"
        now = datetime.now(UTC)
        with UnitOfWork(engine) as ledger:
            ledger.record_browser_run(
                BrowserRunRecord(
                    browser_run_id=browser_run_id,
                    application_id=seeded.application_id,
                    mode=RuntimeMode.SHADOW,
                    ats_kind=seeded.seed.ats_kind,
                    start_state=ApplicationState.RESEARCHED,
                    started_at=now,
                )
            )
        form_map: FormMap | None = None
        signature: str | None = None
        try:
            opened = await browser.open_form(
                OpenFormRequest(
                    browser_run_id=browser_run_id,
                    application_id=seeded.application_id,
                    url=seeded.seed.url,
                    ats_kind=seeded.seed.ats_kind,
                    read_only=True,
                    capabilities=typed_capabilities,
                )
            )
            signature = opened.form_signature
            form_map = await browser.inspect_form(
                InspectFormRequest(
                    browser_run_id=browser_run_id,
                    application_id=seeded.application_id,
                    expected_ats_kind=seeded.seed.ats_kind,
                )
            )
            page_text = browser.source_text(browser_run_id, seeded.application_id)
            with UnitOfWork(engine) as ledger:
                ledger.finish_browser_run(
                    browser_run_id,
                    end_state=ApplicationState.RESEARCHED,
                    form_signature=signature,
                    ended_at=datetime.now(UTC),
                    result="inventory_complete",
                )
            return _Inventory(
                seeded=seeded,
                form_map=form_map,
                page_text=page_text[:30_000],
                role_active=opened.role_active,
                captcha_detected=opened.captcha_detected,
                login_required=opened.login_required,
                error_code=None,
            )
        except Exception as error:
            code = error.code if isinstance(error, BrowserSafetyError) else type(error).__name__
            detail = error.detail if isinstance(error, BrowserSafetyError) else str(error)
            with UnitOfWork(engine) as ledger:
                ledger.finish_browser_run(
                    browser_run_id,
                    end_state=ApplicationState.RESEARCHED,
                    form_signature=signature,
                    ended_at=datetime.now(UTC),
                    result="inventory_failed",
                    error_code=code,
                    error_detail=detail[:4_000],
                )
            return _Inventory(
                seeded=seeded,
                form_map=form_map,
                page_text="",
                role_active=None,
                captcha_detected=None,
                login_required=None,
                error_code=code,
            )
        finally:
            await browser.close_run(browser_run_id)


async def _assess_one(
    *,
    engine: Engine,
    gateway: AzureCompatibleModelGateway,
    semaphore: asyncio.Semaphore,
    inventory: _Inventory,
    resume_text: str,
    run_id: str,
    deployment: str,
    settings: NoPeSettings,
    capabilities: object,
) -> _Assessed:
    from nope.contracts.runtime import RuntimeCapabilities

    if inventory.error_code is not None or inventory.form_map is None:
        return _Assessed(inventory=inventory, assessment=None, model_error="inventory_failed")
    if inventory.role_active is False:
        assessment = ShadowFitAssessment(
            active_role=False,
            india_eligible=False,
            student_eligible=False,
            fit_score=0,
            fit_reasons=(),
            evidence_gaps=("role is not active",),
            recommendation="skip",
        )
        _advance(engine, run_id, inventory.seeded.application_id, (ApplicationState.SCORED,))
        return _Assessed(inventory=inventory, assessment=assessment, model_error=None)

    prompt = _fit_prompt(inventory, resume_text, settings)
    call_id = f"fit-{uuid.uuid4().hex}"
    started = datetime.now(UTC)
    request = ModelRequest(
        call_id=call_id,
        run_id=run_id,
        reason="operator_authorized_shadow_fit",
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        related_job_id=inventory.seeded.job.job_id,
        related_application_id=inventory.seeded.application_id,
        capabilities=cast(RuntimeCapabilities, capabilities),
    )
    async with semaphore:
        try:
            result = await gateway.generate_structured(request, ShadowFitAssessment)
        except Exception as error:
            _record_model_call(
                engine=engine,
                request=request,
                deployment=deployment,
                started=started,
                completed=datetime.now(UTC),
                status="failed",
                input_tokens=0,
                output_tokens=0,
                cost=Decimal(0),
                diagnostic=f"{type(error).__name__}: {error}"[:4_000],
            )
            return _Assessed(
                inventory=inventory,
                assessment=None,
                model_error=type(error).__name__,
            )
    _record_model_call(
        engine=engine,
        request=request,
        deployment=deployment,
        started=started,
        completed=datetime.now(UTC),
        status="success",
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
        cost=result.usage.estimated_cost_usd,
        diagnostic=None,
    )
    _advance(engine, run_id, inventory.seeded.application_id, (ApplicationState.SCORED,))
    return _Assessed(inventory=inventory, assessment=result.data, model_error=None)


async def _complete_one(
    *,
    engine: Engine,
    browser: BrowserManager,
    package_store: InMemoryFrozenPackageStore,
    semaphore: asyncio.Semaphore,
    item: _Assessed,
    settings: NoPeSettings,
    release: RunRelease,
    resume_path: Path,
    capabilities: object,
    output_path: Path,
    run_id: str,
) -> ShadowJobResult:
    from nope.contracts.runtime import RuntimeCapabilities

    inventory = item.inventory
    if inventory.error_code is not None:
        return _job_result(item, status="inventory_failed", error_code=inventory.error_code)
    if item.model_error is not None:
        return _job_result(item, status="model_failed", error_code=item.model_error)
    if item.assessment is None or inventory.form_map is None:
        return _job_result(item, status="assessment_missing", error_code="ASSESSMENT_MISSING")
    if inventory.login_required:
        _advance(
            engine,
            run_id,
            inventory.seeded.application_id,
            (
                ApplicationState.WRITING_READY,
                ApplicationState.FORM_OPENED,
                ApplicationState.SKIPPED_LOGIN_REQUIRED,
            ),
        )
        return _job_result(item, status="skipped_login", error_code="LOGIN_REQUIRED")
    if (
        not item.assessment.active_role
        or not item.assessment.india_eligible
        or not item.assessment.student_eligible
        or item.assessment.recommendation != "proceed"
        or item.assessment.fit_score < settings.application.minimum_fit_score
    ):
        _advance(
            engine,
            run_id,
            inventory.seeded.application_id,
            (ApplicationState.SKIPPED_LOW_SCORE,),
        )
        return _job_result(item, status="skipped_fit", error_code=None)

    _advance(
        engine,
        run_id,
        inventory.seeded.application_id,
        (
            ApplicationState.WRITING_READY,
            ApplicationState.FORM_OPENED,
            ApplicationState.FORM_MAPPED,
            ApplicationState.ANSWERS_PREPARED,
        ),
    )
    plan = _make_plan(
        form_map=inventory.form_map,
        seeded=inventory.seeded,
        settings=settings,
        release=release,
        resume_path=resume_path,
    )
    package_store.add(plan)
    package_path = output_path / f"package-{inventory.seeded.seed.seed_id}.json"
    _write_private_json(package_path, plan.model_dump(mode="json"))
    with UnitOfWork(engine, run_id=run_id) as ledger:
        for question in plan.form_map.questions:
            ledger.ensure_question(question)
        for binding in plan.bindings:
            ledger.ensure_proposed_response(
                binding.response,
                redaction_class="sensitive" if binding.response.sensitive else "public",
            )
        application = ledger.get_application(inventory.seeded.application_id)
        ledger.record_prepared_package(
            plan.package,
            artifact_path=str(package_path),
            expected_version=application.version,
            run_id=run_id,
        )
    _advance(
        engine,
        run_id,
        inventory.seeded.application_id,
        (ApplicationState.PACKAGE_FROZEN, ApplicationState.SUBMISSION_FORM_OPENED),
    )

    async with semaphore:
        browser_run_id = f"fill-{uuid.uuid4().hex}"
        with UnitOfWork(engine) as ledger:
            ledger.record_browser_run(
                BrowserRunRecord(
                    browser_run_id=browser_run_id,
                    application_id=inventory.seeded.application_id,
                    mode=RuntimeMode.SHADOW,
                    ats_kind=inventory.seeded.seed.ats_kind,
                    start_state=ApplicationState.SUBMISSION_FORM_OPENED,
                    started_at=datetime.now(UTC),
                )
            )
        signature: str | None = None
        try:
            opened = await browser.open_form(
                OpenFormRequest(
                    browser_run_id=browser_run_id,
                    application_id=inventory.seeded.application_id,
                    url=inventory.seeded.seed.url,
                    ats_kind=inventory.seeded.seed.ats_kind,
                    read_only=False,
                    capabilities=cast(RuntimeCapabilities, capabilities),
                )
            )
            signature = opened.form_signature
            await browser.inspect_form(
                InspectFormRequest(
                    browser_run_id=browser_run_id,
                    application_id=inventory.seeded.application_id,
                    expected_ats_kind=inventory.seeded.seed.ats_kind,
                )
            )
            _advance(
                engine,
                run_id,
                inventory.seeded.application_id,
                (ApplicationState.FORM_REVALIDATED,),
            )
            filled = await browser.fill_form(
                FillFormRequest(
                    browser_run_id=browser_run_id,
                    application_id=inventory.seeded.application_id,
                    package_sha256=plan.package.package_sha256,
                    expected_form_signature=plan.package.inspected_form_signature,
                )
            )
            attempts = filled.attempts.fill_attempts
            if filled.all_required_fields_valid:
                _advance(
                    engine,
                    run_id,
                    inventory.seeded.application_id,
                    (ApplicationState.FORM_FILLED,),
                )
                status = "shadow_filled"
                error_code = None
            else:
                _advance(
                    engine,
                    run_id,
                    inventory.seeded.application_id,
                    (ApplicationState.SKIPPED_FILL_VALIDATION,),
                )
                status = "fill_validation_failed"
                error_code = "FILL_VALIDATION_REJECTED"
            end_state = _application_state(engine, inventory.seeded.application_id)
            with UnitOfWork(engine) as ledger:
                ledger.finish_browser_run(
                    browser_run_id,
                    end_state=end_state,
                    form_signature=filled.final_form_signature,
                    ended_at=datetime.now(UTC),
                    result=status,
                    error_code=error_code,
                )
            return _job_result(
                item,
                status=status,
                error_code=error_code,
                fill_attempt_count=len(attempts),
                filled_count=sum(attempt.result == "filled" for attempt in attempts),
            )
        except Exception as error:
            code = error.code if isinstance(error, BrowserSafetyError) else type(error).__name__
            detail = error.detail if isinstance(error, BrowserSafetyError) else str(error)
            current = _application_state(engine, inventory.seeded.application_id)
            target = _failure_state(code, current)
            if target is not None:
                _advance(engine, run_id, inventory.seeded.application_id, (target,))
            with UnitOfWork(engine) as ledger:
                ledger.finish_browser_run(
                    browser_run_id,
                    end_state=_application_state(engine, inventory.seeded.application_id),
                    form_signature=signature,
                    ended_at=datetime.now(UTC),
                    result="shadow_blocked",
                    error_code=code,
                    error_detail=detail[:4_000],
                )
            return _job_result(item, status="shadow_blocked", error_code=code)
        finally:
            await browser.close_run(browser_run_id)


def _job_result(
    item: _Assessed,
    *,
    status: str,
    error_code: str | None,
    fill_attempt_count: int = 0,
    filled_count: int = 0,
) -> ShadowJobResult:
    inventory = item.inventory
    form_map = inventory.form_map
    return ShadowJobResult(
        seed_id=inventory.seeded.seed.seed_id,
        company_name=inventory.seeded.seed.company_name,
        role_title=inventory.seeded.seed.role_title,
        ats_kind=inventory.seeded.seed.ats_kind,
        status=status,
        role_active=inventory.role_active,
        fit_score=item.assessment.fit_score if item.assessment else None,
        captcha_detected=inventory.captcha_detected,
        login_required=inventory.login_required,
        question_count=len(form_map.questions) if form_map else 0,
        unknown_required_count=len(form_map.unknown_required_question_ids) if form_map else 0,
        fill_attempt_count=fill_attempt_count,
        filled_count=filled_count,
        error_code=error_code,
    )


def _make_plan(
    *,
    form_map: FormMap,
    seeded: _SeededJob,
    settings: NoPeSettings,
    release: RunRelease,
    resume_path: Path,
) -> FrozenFillPlan:
    now = datetime.now(UTC)
    mappings: list[FieldMapping] = []
    bindings: list[FillBinding] = []
    for mapping in form_map.mappings:
        question = next(
            item for item in form_map.questions if item.question_id == mapping.question_id
        )
        resolved = _response_value(question, mapping.semantic_key, settings, resume_path)
        if resolved is None:
            mappings.append(mapping)
            continue
        response_id = sha256_contract(
            {
                "application_id": seeded.application_id,
                "question_id": question.question_id,
                "value": resolved,
            }
        )
        selected = mapping.model_copy(update={"answer_id": response_id})
        response = ProposedResponse(
            response_id=response_id,
            application_id=seeded.application_id,
            question_id=question.question_id,
            value=cast(JsonPayload, resolved),
            source="candidate_fact" if mapping.semantic_key != "resume" else "deterministic",
            sensitive=question.sensitive,
            candidate_fact_ids=(f"candidate.{mapping.semantic_key}",),
            created_at=now,
        )
        upload = mapping.semantic_key == "resume"
        mappings.append(selected)
        bindings.append(
            FillBinding(
                mapping=selected,
                response=response,
                upload_path=str(resume_path) if upload else None,
                upload_sha256=release.hashes.resume_sha256 if upload else None,
            )
        )
    selected_map = form_map.model_copy(update={"mappings": tuple(mappings)})
    package = freeze_application_package(
        package_id=f"package-{uuid.uuid4().hex}",
        application_id=seeded.application_id,
        job_id=seeded.job.job_id,
        release_sha256=release.release_sha256,
        resume_sha256=release.hashes.resume_sha256,
        policy_sha256=release.hashes.config_sha256,
        evidence_bundle_sha256=sha256_contract(
            {
                "job": seeded.job.fingerprint,
                "responses": [item.response.response_id for item in bindings],
            }
        ),
        inspected_form_signature=form_map.form_signature,
        question_ids=tuple(question.question_id for question in form_map.questions),
        selected_answer_ids=tuple(binding.response.response_id for binding in bindings),
        prepared_at=now,
        expires_at=now + timedelta(hours=1),
    )
    return FrozenFillPlan(package=package, form_map=selected_map, bindings=tuple(bindings))


def _response_value(
    question: object,
    semantic_key: str,
    settings: NoPeSettings,
    resume_path: Path,
) -> JsonPayload | None:
    from nope.contracts.forms import ApplicationQuestion

    typed = cast(ApplicationQuestion, question)
    if typed.kind == "hidden":
        return None
    candidate = settings.candidate
    scalar_values: dict[str, str] = {
        "first_name": candidate.legal_name.split(maxsplit=1)[0] if candidate.legal_name else "",
        "last_name": candidate.legal_name.rsplit(maxsplit=1)[-1] if candidate.legal_name else "",
        "full_name": candidate.legal_name,
        "email": candidate.email,
        "phone": candidate.phone,
        "current_company": candidate.current_company,
        "current_country": candidate.current_country,
        "current_location": candidate.current_city,
        "linkedin_url": candidate.linkedin_url,
        "github_url": candidate.github_url,
        "website_url": candidate.portfolio_url,
        "resume": str(resume_path),
    }
    if semantic_key in scalar_values:
        value = scalar_values[semantic_key]
        label = typed.label.casefold()
        if semantic_key == "current_location" and any(
            marker in label for marker in ("fine working", "work from", "office")
        ):
            value = "Yes" if settings.location.on_site_allowed else "No"
        return value or None
    if semantic_key == "cover_letter":
        return None
    if semantic_key == "work_authorization":
        country = settings.candidate.current_country
        allowed = settings.authorization.current_work_authorization_by_country.get(country)
        return None if allowed is None else _option_value(typed.options, allowed)
    if semantic_key == "sponsorship":
        country = settings.candidate.current_country
        required = settings.authorization.requires_sponsorship_by_country.get(country)
        return None if required is None else _option_value(typed.options, required)
    if semantic_key == "demographic_race":
        if not settings.demographics.answer_race_ethnicity_when_exact_option_available:
            return _prefer_not_to_say(typed.options)
        race = settings.demographics.race_ethnicity
        return _exact_option(typed.options, race) if race else None
    if semantic_key.startswith("demographic_"):
        return _prefer_not_to_say(typed.options)
    return None


def _option_value(options: tuple[str, ...], value: bool) -> str | None:
    target = "yes" if value else "no"
    return _exact_option(options, target) or ("Yes" if value else "No")


def _exact_option(options: tuple[str, ...], value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.casefold().split())
    return next(
        (option for option in options if " ".join(option.casefold().split()) == normalized),
        None,
    )


def _prefer_not_to_say(options: tuple[str, ...]) -> str | None:
    return next(
        (
            option
            for option in options
            if any(
                marker in option.casefold()
                for marker in ("prefer not", "decline to", "do not wish", "don't wish")
            )
        ),
        None,
    )


def _fit_prompt(inventory: _Inventory, resume_text: str, settings: NoPeSettings) -> str:
    authorization = {
        "citizenships": settings.authorization.citizenships,
        "work_authorization": settings.authorization.current_work_authorization_by_country,
        "sponsorship": settings.authorization.requires_sponsorship_by_country,
        "graduation_date": settings.candidate.graduation_date,
        "current_country": settings.candidate.current_country,
    }
    return (
        "Assess only from the supplied evidence. Do not invent missing candidate or job facts. "
        "This is a submit-disabled shadow evaluation. active_role means the page presents an open "
        "role. india_eligible means the stated location and legal conditions admit an Indian "
        "candidate, "
        "and student_eligible means the role admits the candidate's current student status. "
        "Recommend proceed only when all three are true and fit_score is supported. Keep each "
        "reason "
        "or evidence gap concise.\n\n"
        f"OPERATOR SEED: {inventory.seeded.seed.model_dump_json()}\n\n"
        f"VERIFIED AUTHORIZATION: {json.dumps(authorization, sort_keys=True)}\n\n"
        f"VERIFIED RESUME TEXT (contact details redacted):\n{resume_text}\n\n"
        f"LIVE ATS PAGE TEXT:\n{inventory.page_text}"
    )


def _raw_job_payload(seed: ShadowJobSeed) -> dict[str, object]:
    if seed.ats_kind is ATSKind.GREENHOUSE:
        return {
            "id": seed.seed_id,
            "title": seed.role_title,
            "company_name": seed.company_name,
            "location": {"name": seed.location},
            "absolute_url": seed.url,
            "active": True,
        }
    return {
        "id": seed.seed_id,
        "text": seed.role_title,
        "company": seed.company_name,
        "categories": {"location": seed.location, "commitment": "Intern"},
        "hostedUrl": seed.url,
        "active": True,
    }


def _read_resume(path: Path) -> tuple[str, str]:
    resolved = path.resolve(strict=True)
    payload = resolved.read_bytes()
    if not payload.startswith(b"%PDF"):
        raise ValueError("shadow resume must be a PDF")
    reader = PdfReader(resolved)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[EMAIL REDACTED]", text)
    text = re.sub(r"(?<!\w)\+?\d[\d ()-]{8,}\d", "[PHONE REDACTED]", text)
    return hashlib.sha256(payload).hexdigest(), text[:18_000]


def _record_model_call(
    *,
    engine: Engine,
    request: ModelRequest,
    deployment: str,
    started: datetime,
    completed: datetime,
    status: str,
    input_tokens: int,
    output_tokens: int,
    cost: Decimal,
    diagnostic: str | None,
) -> None:
    with UnitOfWork(engine) as ledger:
        ledger.record_model_call(
            ModelCallRecord(
                model_call_id=request.call_id,
                run_id=request.run_id,
                job_id=request.related_job_id,
                application_id=request.related_application_id,
                provider="azure_compatible",
                deployment=deployment,
                reason=request.reason,
                prompt_sha256=request.prompt_sha256,
                request_sha256=sha256_contract(request),
                response_schema="ShadowFitAssessment:v1",
                status=status,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                estimated_cost_microusd=int(cost * Decimal(1_000_000)),
                cached=False,
                started_at=started,
                completed_at=completed,
                diagnostic=diagnostic,
            )
        )


def _advance(
    engine: Engine,
    run_id: str,
    application_id: str,
    states: tuple[ApplicationState, ...],
) -> None:
    for state in states:
        with UnitOfWork(engine, run_id=run_id) as ledger:
            RuntimeStateEngine(ledger).transition(
                application_id=application_id,
                to_state=state,
                reason_code=f"SHADOW_{state.value.upper()}",
                occurred_at=datetime.now(UTC),
            )


def _application_state(engine: Engine, application_id: str) -> ApplicationState:
    with UnitOfWork(engine) as ledger:
        return ledger.current_state(application_id)


def _failure_state(code: str, current: ApplicationState) -> ApplicationState | None:
    if current is not ApplicationState.FORM_REVALIDATED:
        return None
    return {
        "REQUIRED_FIELD_UNKNOWN": ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
        "FORM_SIGNATURE_CHANGED": ApplicationState.SKIPPED_CHANGED_FORM,
        "FILL_VALIDATION_REJECTED": ApplicationState.SKIPPED_FILL_VALIDATION,
    }.get(code, ApplicationState.SKIPPED_FILL_VALIDATION)


def _model_totals(engine: Engine, run_id: str) -> tuple[int, int, int, int]:
    from nope.persistence.schema_v1 import model_calls

    with engine.connect() as connection:
        row = connection.execute(
            sa.select(
                sa.func.count(),
                sa.func.coalesce(sa.func.sum(model_calls.c.input_tokens), 0),
                sa.func.coalesce(sa.func.sum(model_calls.c.output_tokens), 0),
                sa.func.coalesce(sa.func.sum(model_calls.c.estimated_cost_microusd), 0),
            ).where(model_calls.c.run_id == run_id)
        ).one()
    return int(row[0]), int(row[1]), int(row[2]), int(row[3])


def _failure_payload(engine: Engine, run_id: str) -> dict[str, object]:
    with engine.connect() as connection:
        release_id = connection.scalar(sa.select(runs.c.release_id).where(runs.c.run_id == run_id))
        if release_id is None:
            raise ValueError("shadow run has no persisted release")
        evaluations = (
            connection.execute(
                sa.select(
                    guardrail_evaluations.c.evaluation_id,
                    guardrail_evaluations.c.application_id,
                    guardrail_evaluations.c.guardrail_id,
                    guardrail_evaluations.c.guardrail_class,
                    guardrail_evaluations.c.reason_code,
                    guardrail_evaluations.c.detail,
                    guardrail_evaluations.c.subject_id,
                    application_questions.c.label,
                    application_questions.c.help_text,
                    application_responses.c.value,
                )
                .select_from(
                    guardrail_evaluations.outerjoin(
                        application_responses,
                        guardrail_evaluations.c.subject_id == application_responses.c.response_id,
                    ).outerjoin(
                        application_questions,
                        application_responses.c.question_id == application_questions.c.question_id,
                    )
                )
                .join(
                    applications,
                    applications.c.application_id == guardrail_evaluations.c.application_id,
                )
                .where(guardrail_evaluations.c.passed.is_(False))
                .where(applications.c.release_id == release_id)
                .order_by(guardrail_evaluations.c.evaluated_at)
            )
            .mappings()
            .all()
        )
        failures = (
            connection.execute(
                sa.select(
                    browser_runs.c.browser_run_id,
                    browser_runs.c.application_id,
                    browser_runs.c.result,
                    browser_runs.c.error_code,
                    browser_runs.c.error_detail,
                    browser_runs.c.field_attempts,
                )
                .join(applications, applications.c.application_id == browser_runs.c.application_id)
                .where(browser_runs.c.error_code.is_not(None))
                .where(applications.c.release_id == release_id)
                .order_by(browser_runs.c.started_at)
            )
            .mappings()
            .all()
        )
    return {
        "run_id": run_id,
        "guardrail_failures": [dict(row) for row in evaluations],
        "browser_failures": [dict(row) for row in failures],
        "later_pass_policy": {
            "new_release_only": ["quality_threshold", "frozen_policy"],
            "never_relax": ["immutable_safety", "submission_disabled", "captcha_no_bypass"],
        },
    }


def _write_private_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    path.chmod(0o600)
