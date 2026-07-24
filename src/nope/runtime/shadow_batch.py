from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
import uuid
from collections.abc import Awaitable, Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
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
from nope.contracts.enums import (
    ApplicationState,
    ATSKind,
    CaptchaState,
    ReleaseState,
    RuntimeMode,
)
from nope.contracts.forms import (
    ApplicationQuestion,
    FieldMapping,
    FormFillAttempt,
    FormMap,
)
from nope.contracts.gateway import (
    FillFormRequest,
    InspectFormRequest,
    ModelRequest,
    OpenFormRequest,
)
from nope.contracts.jobs import CanonicalJob, Company
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.contracts.runtime import RuntimeCapabilities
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
from nope.policy.location import canonical_country, countries_from_locations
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
    jobs: tuple[ShadowJobSeed, ...] = Field(min_length=1, max_length=20)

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


class RequiredQuestionAnswer(ContractModel):
    question_id: str
    answer: str = Field(min_length=1, max_length=4_000)


_REQUIRED_ANSWER_BATCH_SIZE = 12


class RequiredQuestionAnswerBatch(ContractModel):
    required_answers: tuple[RequiredQuestionAnswer, ...] = Field(
        max_length=_REQUIRED_ANSWER_BATCH_SIZE
    )


class ShadowFitAssessment(ContractModel):
    active_role: bool
    india_eligible: bool
    student_eligible: bool
    fit_score: float = Field(ge=0, le=1)
    fit_reasons: tuple[str, ...] = Field(max_length=4)
    evidence_gaps: tuple[str, ...] = Field(max_length=4)
    recommendation: Literal["proceed", "skip"]
    # Fit and question answering use separate calls. Keeping the merged answers
    # on this boundary lets the package freezer remain unchanged while avoiding
    # the old 20-question truncation on large ATS forms.
    # Azure strict JSON Schema requires every declared property to appear in
    # ``required``. The fit prompt explicitly asks for an empty collection;
    # question answering happens in separate bounded calls below.
    required_answers: tuple[RequiredQuestionAnswer, ...] = Field(max_length=200)


class ShadowJobResult(ContractModel):
    seed_id: str
    company_name: str
    role_title: str
    ats_kind: ATSKind
    status: str
    role_active: bool | None
    fit_score: float | None
    captcha_detected: bool | None
    captcha_state: CaptchaState | None = None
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
    headed: bool = False
    persistent_profile_root: Path | None = None
    assessment_concurrency: int = 20

    def __post_init__(self) -> None:
        if not 1 <= self.assessment_concurrency <= 20:
            raise ValueError("assessment concurrency must be between 1 and 20")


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
    captcha_state: CaptchaState | None
    login_required: bool | None
    error_code: str | None
    browser_run_id: str | None = None


@dataclass(frozen=True, slots=True)
class _Assessed:
    inventory: _Inventory
    assessment: ShadowFitAssessment | None
    model_error: str | None


@dataclass(frozen=True, slots=True)
class _AnswerReconciliation:
    answers: tuple[RequiredQuestionAnswer, ...]
    missing_question_ids: tuple[str, ...]
    conflicting_question_ids: tuple[str, ...]
    unexpected_question_ids: tuple[str, ...]


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


PostFillHandler = Callable[
    [BrowserManager, str, FrozenFillPlan, _Assessed, RuntimeCapabilities],
    Awaitable[tuple[str, str | None]],
]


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
    verified_context = _read_verified_context(settings)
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
    session_factory = NativePlaywrightSessionFactory(
        headless=not options.headed,
        persistent_profile_root=options.persistent_profile_root,
    )
    browser = BrowserManager(
        session_factory=session_factory,
        package_store=package_store,
        failure_sink=SqliteBrowserFailureSink(engine),
        clock=_SystemClock(),
        policy_sha256=release.hashes.config_sha256,
    )
    browser_semaphore = asyncio.Semaphore(options.concurrency)
    model_semaphore = asyncio.Semaphore(options.assessment_concurrency)
    asyncio.get_running_loop().set_default_executor(
        ThreadPoolExecutor(
            max_workers=options.assessment_concurrency,
            thread_name_prefix="nope-shadow-assessment",
        )
    )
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
                        keep_open=True,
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
                        verified_context=verified_context,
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
                        post_fill=None,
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
    verified_context = _read_verified_context(settings)
    hashes = ReleaseHashes(
        config_sha256=settings.sha256(),
        dossier_sha256=hashlib.sha256(f"{resume_text}\n{verified_context}".encode()).hexdigest(),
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
    mode: RuntimeMode = RuntimeMode.SHADOW,
    insert_release: bool = True,
    insert_run: bool = True,
) -> tuple[_SeededJob, ...]:
    now = datetime.now(UTC)
    capabilities = settings.capabilities(run_id=run_id, release=release, attended=True)
    with UnitOfWork(engine, run_id=run_id) as ledger:
        if insert_release:
            ledger.insert_release(release)
        if insert_run:
            ledger.insert_run(
                RunRecord(
                    run_id=run_id,
                    mode=mode,
                    release_id=release.release_id,
                    started_at=now,
                    settings_sha256=settings.sha256(),
                    process_id=os.getpid(),
                    provider_config={
                        "model": "azure",
                        "web": "fixture",
                        "submission": (
                            "enabled"
                            if mode in {RuntimeMode.PILOT, RuntimeMode.LIVE}
                            else "disabled"
                        ),
                    },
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
                        {
                            "job_id": job.job_id,
                            "candidate_email": settings.candidate.email.casefold().strip(),
                        }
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
    keep_open: bool = False,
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
                    mode=typed_capabilities.mode,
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
                    read_only=not keep_open,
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
            if not keep_open:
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
                captcha_state=opened.captcha_state,
                login_required=opened.login_required,
                error_code=None,
                browser_run_id=browser_run_id if keep_open else None,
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
                captcha_state=None,
                login_required=None,
                error_code=code,
                browser_run_id=None,
            )
        finally:
            if not keep_open or form_map is None:
                await browser.close_run(browser_run_id)


async def _assess_one(
    *,
    engine: Engine,
    gateway: AzureCompatibleModelGateway,
    semaphore: asyncio.Semaphore,
    inventory: _Inventory,
    resume_text: str,
    verified_context: str,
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
            required_answers=(),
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
                response_schema="ShadowFitAssessment:v1",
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
        response_schema="ShadowFitAssessment:v1",
    )
    _advance(engine, run_id, inventory.seeded.application_id, (ApplicationState.SCORED,))
    assessment = result.data.model_copy(update={"required_answers": ()})
    if not assessment.active_role or assessment.fit_score < settings.application.minimum_fit_score:
        return _Assessed(inventory=inventory, assessment=assessment, model_error=None)

    candidates = _required_question_candidates(inventory.form_map)
    model_questions = tuple(
        question
        for question in candidates
        if not question.sensitive
        and not _model_answer_forbidden(question)
        and _ordinary_required_fallback(question) is None
    )
    batches = _question_batches(model_questions)
    batch_results = await asyncio.gather(
        *(
            _answer_question_batch(
                engine=engine,
                gateway=gateway,
                semaphore=semaphore,
                inventory=inventory,
                questions=batch,
                batch_number=index,
                batch_count=len(batches),
                resume_text=resume_text,
                verified_context=verified_context,
                run_id=run_id,
                deployment=deployment,
                settings=settings,
                capabilities=cast(RuntimeCapabilities, capabilities),
            )
            for index, batch in enumerate(batches, start=1)
        )
    )
    reconciled = _reconcile_required_answers(candidates, batch_results)
    evidence_gaps = assessment.evidence_gaps
    if reconciled.missing_question_ids:
        diagnostic = (
            f"{len(reconciled.missing_question_ids)} required question(s) need "
            "deterministic policy or application skip"
        )
        evidence_gaps = (*evidence_gaps[:3], diagnostic)
    assessment = assessment.model_copy(
        update={
            "required_answers": reconciled.answers,
            "evidence_gaps": evidence_gaps,
        }
    )
    return _Assessed(inventory=inventory, assessment=assessment, model_error=None)


async def _answer_question_batch(
    *,
    engine: Engine,
    gateway: AzureCompatibleModelGateway,
    semaphore: asyncio.Semaphore,
    inventory: _Inventory,
    questions: tuple[ApplicationQuestion, ...],
    batch_number: int,
    batch_count: int,
    resume_text: str,
    verified_context: str,
    run_id: str,
    deployment: str,
    settings: NoPeSettings,
    capabilities: RuntimeCapabilities,
) -> tuple[RequiredQuestionAnswer, ...]:
    prompt = _required_answers_prompt(
        inventory,
        resume_text,
        verified_context,
        settings,
        questions,
        batch_number=batch_number,
        batch_count=batch_count,
    )
    request = ModelRequest(
        call_id=f"required-answers-{batch_number}-{uuid.uuid4().hex}",
        run_id=run_id,
        reason="operator_authorized_required_question_answers",
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        related_job_id=inventory.seeded.job.job_id,
        related_application_id=inventory.seeded.application_id,
        capabilities=capabilities,
    )
    started = datetime.now(UTC)
    async with semaphore:
        try:
            result = await gateway.generate_structured(request, RequiredQuestionAnswerBatch)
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
                response_schema="RequiredQuestionAnswerBatch:v1",
            )
            # One malformed or unavailable batch must not erase good answers
            # from other batches. Reconciliation below records these questions
            # as missing and permits only narrow deterministic fallbacks.
            return ()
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
        response_schema="RequiredQuestionAnswerBatch:v1",
    )
    return result.data.required_answers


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
    post_fill: PostFillHandler | None,
) -> ShadowJobResult:
    inventory = item.inventory
    if inventory.error_code is not None:
        return _job_result(item, status="inventory_failed", error_code=inventory.error_code)
    if item.model_error is not None:
        await _close_retained_inventory(engine, browser, inventory, "model_failed")
        return _job_result(item, status="model_failed", error_code=item.model_error)
    if item.assessment is None or inventory.form_map is None:
        await _close_retained_inventory(engine, browser, inventory, "assessment_missing")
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
        await _close_retained_inventory(engine, browser, inventory, "skipped_login")
        return _job_result(item, status="skipped_login", error_code="LOGIN_REQUIRED")
    if (
        not item.assessment.active_role
        or item.assessment.fit_score < settings.application.minimum_fit_score
    ):
        _advance(
            engine,
            run_id,
            inventory.seeded.application_id,
            (ApplicationState.SKIPPED_LOW_SCORE,),
        )
        await _close_retained_inventory(engine, browser, inventory, "skipped_fit")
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
        assessment=item.assessment,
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
        browser_run_id = inventory.browser_run_id or f"fill-{uuid.uuid4().hex}"
        if inventory.browser_run_id is None:
            with UnitOfWork(engine) as ledger:
                ledger.record_browser_run(
                    BrowserRunRecord(
                        browser_run_id=browser_run_id,
                        application_id=inventory.seeded.application_id,
                        mode=cast(RuntimeCapabilities, capabilities).mode,
                        ats_kind=inventory.seeded.seed.ats_kind,
                        start_state=ApplicationState.SUBMISSION_FORM_OPENED,
                        started_at=datetime.now(UTC),
                    )
                )
        signature: str | None = None
        verification_parked = False
        diagnostic_paths: tuple[str, ...] = ()
        attempts: tuple[FormFillAttempt, ...] = ()
        try:
            if inventory.browser_run_id is None:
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
            else:
                signature = inventory.form_map.form_signature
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
                if post_fill is None:
                    # Shadow stops before every submit but still exercises the
                    # non-clicking pointer/actionability boundary. A form is
                    # ready only if no dynamic CAPTCHA appears there.
                    await browser.validate_submission_preflight(
                        browser_run_id,
                        inventory.seeded.application_id,
                    )
                    status = "shadow_filled"
                    error_code = None
                else:
                    status, error_code = await post_fill(
                        browser,
                        browser_run_id,
                        plan,
                        item,
                        cast(RuntimeCapabilities, capabilities),
                    )
                    verification_parked = status == "email_verification_required"
                    if status in {
                        "email_verification_required",
                        "submission_failed",
                        "submission_uncertain",
                    }:
                        diagnostic_paths = tuple(
                            str(
                                output_path / f"diagnostic-{inventory.seeded.seed.seed_id}.{suffix}"
                            )
                            for suffix in ("png", "html", "json")
                        )
                        await browser.capture_diagnostic(
                            browser_run_id,
                            inventory.seeded.application_id,
                            screenshot_path=diagnostic_paths[0],
                            dom_path=diagnostic_paths[1],
                            metadata_path=diagnostic_paths[2],
                        )
            else:
                _advance(
                    engine,
                    run_id,
                    inventory.seeded.application_id,
                    (ApplicationState.SKIPPED_FILL_VALIDATION,),
                )
                status = "fill_validation_failed"
                error_code = "FILL_VALIDATION_REJECTED"
            if not verification_parked:
                end_state = _application_state(engine, inventory.seeded.application_id)
                with UnitOfWork(engine) as ledger:
                    ledger.finish_browser_run(
                        browser_run_id,
                        end_state=end_state,
                        form_signature=filled.final_form_signature,
                        ended_at=datetime.now(UTC),
                        result=status,
                        error_code=error_code,
                        artifact_paths=diagnostic_paths,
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
            if code == "CAPTCHA_INTERACTIVE_REQUIRED":
                diagnostic_paths = tuple(
                    str(output_path / f"diagnostic-{inventory.seeded.seed.seed_id}.{suffix}")
                    for suffix in ("png", "html", "json")
                )
                await browser.capture_diagnostic(
                    browser_run_id,
                    inventory.seeded.application_id,
                    screenshot_path=diagnostic_paths[0],
                    dom_path=diagnostic_paths[1],
                    metadata_path=diagnostic_paths[2],
                )
            with UnitOfWork(engine) as ledger:
                ledger.finish_browser_run(
                    browser_run_id,
                    end_state=_application_state(engine, inventory.seeded.application_id),
                    form_signature=signature,
                    ended_at=datetime.now(UTC),
                    result="shadow_blocked",
                    error_code=code,
                    error_detail=detail[:4_000],
                    artifact_paths=diagnostic_paths,
                )
            return _job_result(
                item,
                status="shadow_blocked",
                error_code=code,
                fill_attempt_count=len(attempts),
                filled_count=sum(attempt.result == "filled" for attempt in attempts),
            )
        finally:
            if not verification_parked:
                await browser.close_run(browser_run_id)


async def _close_retained_inventory(
    engine: Engine,
    browser: BrowserManager,
    inventory: _Inventory,
    result: str,
) -> None:
    if inventory.browser_run_id is None:
        return
    with UnitOfWork(engine) as ledger:
        ledger.finish_browser_run(
            inventory.browser_run_id,
            end_state=_application_state(engine, inventory.seeded.application_id),
            form_signature=(inventory.form_map.form_signature if inventory.form_map else None),
            ended_at=datetime.now(UTC),
            result=result,
        )
    await browser.close_run(inventory.browser_run_id)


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
        captcha_state=inventory.captcha_state,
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
    assessment: ShadowFitAssessment,
    settings: NoPeSettings,
    release: RunRelease,
    resume_path: Path,
) -> FrozenFillPlan:
    now = datetime.now(UTC)
    mappings: list[FieldMapping] = []
    bindings: list[FillBinding] = []
    reconciled = _reconcile_required_answers(
        _required_question_candidates(form_map),
        (assessment.required_answers,),
    )
    model_answers = {item.question_id: item.answer for item in reconciled.answers}
    for mapping in form_map.mappings:
        question = next(
            item for item in form_map.questions if item.question_id == mapping.question_id
        )
        if mapping.semantic_key == "model_required":
            model_answer = model_answers.get(question.question_id)
            resolved = _normalized_model_answer(question, model_answer)
            response_source: Literal["model", "deterministic"] = "model"
            if resolved is None:
                resolved = _ordinary_required_fallback(question)
                response_source = "deterministic"
        else:
            resolved = _response_value(
                question,
                mapping.semantic_key,
                settings,
                resume_path,
                location_hint=seeded.seed.location,
            )
            response_source = "deterministic"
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
            source=(
                response_source
                if mapping.semantic_key == "model_required"
                else "candidate_fact"
                if mapping.semantic_key != "resume"
                else "deterministic"
            ),
            sensitive=question.sensitive,
            candidate_fact_ids=(
                ()
                if mapping.semantic_key == "model_required"
                else (f"candidate.{mapping.semantic_key}",)
            ),
            created_at=now,
        )
        upload = mapping.semantic_key == "resume" and question.kind == "file"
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
    *,
    location_hint: str = "",
) -> JsonPayload | None:
    from nope.contracts.forms import ApplicationQuestion

    typed = cast(ApplicationQuestion, question)
    if typed.kind == "hidden":
        return None
    if semantic_key == "resume" and typed.kind != "file":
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
        # A verified GitHub profile is a truthful engineering-portfolio
        # fallback only when the candidate explicitly allows project sharing.
        # Do not manufacture a standalone portfolio URL.
        "website_url": candidate.portfolio_url
        or (candidate.github_url if candidate.share_personal_projects else ""),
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
    if semantic_key == "grade_point_average":
        if candidate.grade_point_average is None or candidate.grade_point_scale is None:
            return None
        prompt = _normalized_question_text(typed)
        target_match = re.search(
            r"(?:on a|out of|scale(?: of)?)\s*(\d+(?:\.\d+)?)",
            prompt,
        )
        gpa_value = candidate.grade_point_average
        if target_match is not None:
            target_scale = Decimal(target_match.group(1))
            gpa_value = gpa_value * target_scale / candidate.grade_point_scale
        rounded = gpa_value.quantize(Decimal("0.01"))
        return format(rounded.normalize(), "f")
    if semantic_key == "university":
        if not candidate.university:
            return None
        if typed.options:
            target = _school_match_key(candidate.university)
            exact = next(
                (option for option in typed.options if _school_match_key(option) == target),
                None,
            )
            return exact or next(
                (option for option in typed.options if "school not listed" in option.casefold()),
                None,
            )
        # Greenhouse's remote school directory exposes "Other" when the
        # verified institution is absent. The fixed resume still carries the
        # exact institution; selecting Other is truthful and widget-valid.
        if typed.kind == "combobox":
            return "Other"
        return candidate.university
    if semantic_key == "undergraduate_degree":
        if typed.options or typed.kind in {"select", "combobox"}:
            category = candidate.undergraduate_degree_category
            if not category:
                return None
            exact_degree_value = _exact_control_value(typed, category)
            if exact_degree_value is not None:
                return exact_degree_value
            if "bachelor" in category.casefold():
                return next(
                    (
                        option
                        for option in typed.options
                        if "bachelor" in option.casefold()
                        or re.search(r"\bb\.?sc\.?\b", option, re.IGNORECASE)
                    ),
                    None,
                )
            return None
        return candidate.undergraduate_degree or None
    if semantic_key == "academic_discipline":
        return _exact_control_value(typed, candidate.academic_discipline)
    if semantic_key == "graduation_date":
        return candidate.graduation_date or None
    if semantic_key in {"graduation_month", "graduation_year"}:
        match = re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?", candidate.graduation_date)
        if match is None:
            return None
        if semantic_key == "graduation_year":
            return match.group(1)
        return _exact_control_value(
            typed,
            (
                "January February March April May June July August September October "
                "November December"
            ).split()[int(match.group(2)) - 1],
        )
    if semantic_key == "current_country_presence":
        prompt = _normalized_question_text(typed)
        return _boolean_control_value(
            typed,
            bool(candidate.current_country and candidate.current_country.casefold() in prompt),
        )
    if semantic_key == "preferred_technical_area":
        return _exact_control_value(typed, candidate.preferred_technical_area)
    if semantic_key == "project_share_available":
        return _boolean_control_value(typed, candidate.share_personal_projects)
    if semantic_key == "current_offers":
        return candidate.current_offers_summary or None
    if semantic_key == "spoken_language":
        ordinal = re.search(r"\blanguage\s+(\d+)\b", _normalized_question_text(typed))
        if ordinal is None:
            return None
        index = int(ordinal.group(1)) - 1
        if not 0 <= index < len(candidate.spoken_languages):
            return None
        return _exact_control_value(typed, candidate.spoken_languages[index])
    if semantic_key == "internship_hours_per_week":
        hours = candidate.internship_hours_per_week
        if hours is None:
            return None
        if "if less than 40" in _normalized_question_text(typed) and hours >= 40:
            return f"Not applicable - available {hours} hours per week."
        return str(hours)
    if semantic_key == "internship_availability":
        return candidate.internship_availability_text or None
    if semantic_key == "recruiting_privacy_consent":
        accepted = settings.application.accept_recruiting_privacy_terms
        if typed.kind == "checkbox" and not typed.options:
            return accepted
        if typed.options:
            markers = (
                ("yes", "agree", "acknowledge", "accept")
                if accepted
                else ("no", "disagree", "decline", "do not accept")
            )
            return next(
                (
                    option
                    for option in typed.options
                    if any(marker in option.casefold() for marker in markers)
                ),
                None,
            )
        if typed.kind == "combobox":
            return "I Agree" if accepted else "I Disagree"
        return "Yes" if accepted else "No"
    if semantic_key == "onsite_acknowledgement":
        return _boolean_control_value(typed, settings.location.on_site_allowed)
    if semantic_key == "career_fair_attendance":
        return _boolean_control_value(typed, False)
    if semantic_key == "years_experience":
        # The verified Example Cloud placement was an internship; applications
        # asking for full years of professional experience should receive zero.
        if typed.options:
            zero_band = next(
                (
                    option
                    for option in typed.options
                    if re.match(r"^\s*0(?:\D|$)", option) or "less than 1" in option.casefold()
                ),
                None,
            )
            return zero_band
        if typed.kind == "combobox":
            # Search-backed Greenhouse controls expose options only when open.
            # The verified zero full-time years belongs to the common lowest
            # band, and the browser still requires an exact visible match.
            return "0-2"
        return "0"
    if semantic_key == "current_salary":
        # The verified internship ended on 2026-07-10. The candidate is not
        # currently salaried, so zero is factual and not a compensation target.
        return "0"
    if semantic_key == "current_stipend":
        return "0"
    if semantic_key == "notice_period":
        if typed.options and "not currently employed" in candidate.current_company.casefold():
            return next(
                (option for option in typed.options if "immediate" in option.casefold()),
                None,
            )
        return "0"
    if semantic_key == "availability":
        if typed.kind in {"text", "textarea"} and "day" not in typed.label.casefold():
            return (
                "Immediately"
                if "remote" in location_hint.casefold()
                else candidate.availability_date or None
            )
        return "0" if "remote" in location_hint.casefold() else candidate.availability_date or None
    if semantic_key == "expected_salary":
        salary_target = settings.salary.numeric_policy_by_country.get(candidate.current_country)
        if salary_target is None:
            return settings.salary.free_text_policy or None
        prompt = f"{typed.label} {typed.help_text or ''}".casefold()
        if "lpa" in prompt or "lakh" in prompt:
            return str(salary_target / Decimal("100000"))
        return str(salary_target)
    if semantic_key == "expected_stipend":
        stipend = settings.salary.internship_stipend_monthly_by_country.get(
            candidate.current_country
        )
        return None if stipend is None else str(stipend)
    if semantic_key == "work_authorization":
        country = _sensitive_question_country(typed, settings, location_hint)
        allowed = _country_policy_value(
            settings.authorization.current_work_authorization_by_country,
            country,
        )
        return None if allowed is None else _work_authorization_value(typed, allowed)
    if semantic_key == "sponsorship":
        country = _sensitive_question_country(typed, settings, location_hint)
        required = _country_policy_value(
            settings.authorization.requires_sponsorship_by_country,
            country,
        )
        return None if required is None else _sponsorship_value(typed, required)
    if semantic_key == "nationality":
        if len(settings.authorization.citizenships) != 1:
            return None
        return _exact_control_value(typed, settings.authorization.citizenships[0])
    if semantic_key == "demographic_race":
        if not settings.demographics.answer_race_ethnicity_when_exact_option_available:
            return _prefer_not_to_say(typed.options)
        race = settings.demographics.race_ethnicity
        return _exact_option(typed.options, race) if race else None
    if semantic_key == "demographic_gender":
        gender = settings.demographics.gender_identity
        return _exact_option(typed.options, gender) if gender else _prefer_not_to_say(typed.options)
    if semantic_key == "demographic_disability":
        disability = settings.demographics.has_disability
        return (
            _status_option(typed.options, disability)
            if disability is not None
            else _prefer_not_to_say(typed.options)
        )
    if semantic_key == "demographic_veteran":
        veteran = settings.demographics.is_veteran
        return (
            _status_option(typed.options, veteran)
            if veteran is not None
            else _prefer_not_to_say(typed.options)
        )
    if semantic_key.startswith("demographic_"):
        return _prefer_not_to_say(typed.options)
    return None


def _required_question_candidates(form_map: FormMap) -> tuple[ApplicationQuestion, ...]:
    """Return real required questions in inspected order, excluding DOM/widget noise."""

    unknown_ids = set(form_map.unknown_required_question_ids)
    grouped_widget_counts: dict[str, int] = {}
    for question in form_map.questions:
        if question.kind not in {"checkbox", "radio"} or question.options:
            continue
        base_key = re.sub(r"#\d+$", "", question.stable_key)
        grouped_widget_counts[base_key] = grouped_widget_counts.get(base_key, 0) + 1
    repeated_widget_bases = {key for key, count in grouped_widget_counts.items() if count > 1}
    return tuple(
        question
        for question in form_map.questions
        if question.question_id in unknown_ids
        and question.required
        and not _is_optional_or_widget_noise(question, repeated_widget_bases)
    )


def _is_optional_or_widget_noise(
    question: ApplicationQuestion,
    repeated_widget_bases: set[str] | frozenset[str],
) -> bool:
    label = " ".join(question.label.casefold().split())
    stable_key = " ".join(question.stable_key.casefold().split())
    combined = f"{stable_key} {label} {(question.help_text or '').casefold()}"
    base_key = re.sub(r"#\d+$", "", question.stable_key)
    if not question.required or question.kind in {"hidden", "file"}:
        return True
    if any(marker in combined for marker in ("captcha", "baseTemplate".casefold())):
        return True
    if label in {"", "unlabeled field", "start typing...", "loading"}:
        return True
    if label.startswith("optional") or "(optional)" in label:
        return True
    # Some rendered multi-choice widgets expose every child option as a
    # required input. Those children are not independent questions and must not
    # consume model slots. Correct grouped controls carry their options on one
    # ApplicationQuestion and therefore do not match this branch.
    if base_key in repeated_widget_bases and not question.options:
        return True
    if (
        label in {"yes", "no", "on", "off"}
        and stable_key.startswith("cards[")
        and not question.help_text
    ):
        return True
    return False


def _question_batches(
    questions: Sequence[ApplicationQuestion],
    *,
    batch_size: int = _REQUIRED_ANSWER_BATCH_SIZE,
) -> tuple[tuple[ApplicationQuestion, ...], ...]:
    if not 1 <= batch_size <= _REQUIRED_ANSWER_BATCH_SIZE:
        raise ValueError("required-answer batch size is outside the schema bound")
    return tuple(
        tuple(questions[start : start + batch_size])
        for start in range(0, len(questions), batch_size)
    )


def _reconcile_required_answers(
    questions: Sequence[ApplicationQuestion],
    batch_answers: Iterable[Sequence[RequiredQuestionAnswer]],
) -> _AnswerReconciliation:
    """Merge partial model batches by exact ID and fail closed on conflicts."""

    questions_by_id = {question.question_id: question for question in questions}
    proposed: dict[str, list[str]] = {question.question_id: [] for question in questions}
    unexpected: set[str] = set()
    for batch in batch_answers:
        for item in batch:
            question = questions_by_id.get(item.question_id)
            if question is None:
                unexpected.add(item.question_id)
                continue
            # Deterministic fallbacks and policy-owned questions always outrank
            # model output, including output injected under a valid-looking ID.
            if (
                question.sensitive
                or _model_answer_forbidden(question)
                or _ordinary_required_fallback(question) is not None
            ):
                continue
            proposed[item.question_id].append(item.answer)

    answers: list[RequiredQuestionAnswer] = []
    missing: list[str] = []
    conflicts: list[str] = []
    for question in questions:
        if _ordinary_required_fallback(question) is not None:
            continue
        raw_values = proposed[question.question_id]
        normalized_values = {
            " ".join(value.casefold().split()) for value in raw_values if value.strip()
        }
        if len(normalized_values) > 1:
            conflicts.append(question.question_id)
            missing.append(question.question_id)
            continue
        if not raw_values or not normalized_values:
            missing.append(question.question_id)
            continue
        normalized = _normalized_model_answer(question, raw_values[0])
        if normalized is None:
            missing.append(question.question_id)
            continue
        if normalized is True:
            answer = "Yes"
        elif normalized is False:
            answer = "No"
        elif isinstance(normalized, str):
            answer = normalized
        else:
            missing.append(question.question_id)
            continue
        answers.append(RequiredQuestionAnswer(question_id=question.question_id, answer=answer))
    return _AnswerReconciliation(
        answers=tuple(answers),
        missing_question_ids=tuple(missing),
        conflicting_question_ids=tuple(conflicts),
        unexpected_question_ids=tuple(sorted(unexpected)),
    )


def _normalized_model_answer(
    question: ApplicationQuestion,
    answer: str | None,
) -> JsonPayload | None:
    if answer is None or question.kind in {"hidden", "file"}:
        return None
    stripped = answer.strip()[:4_000]
    if not stripped:
        return None
    if question.options:
        return _exact_option(question.options, stripped)
    if question.kind == "checkbox":
        normalized = " ".join(stripped.casefold().split())
        if normalized in {"yes", "true", "checked", "select", "selected"}:
            return True
        if normalized in {"no", "false", "unchecked", "do not select", "not selected"}:
            return False
        return None
    return stripped


def _model_answer_forbidden(question: ApplicationQuestion) -> bool:
    """Keep policy/sensitive decisions outside the model even when mapping missed them."""

    prompt = _normalized_question_text(question)
    return any(
        marker in prompt
        for marker in (
            "work authorization",
            "authorized to work",
            "right to work",
            "visa",
            "sponsor",
            "citizen",
            "citizenship",
            "nationality",
            "legal attestation",
            "legally",
            "consent",
            "certify",
            "certification of",
            "privacy policy",
            "terms and conditions",
            "background check",
            "criminal history",
            "race",
            "ethnicity",
            "gender",
            "disability",
            "veteran",
            "sexual orientation",
            "salary history",
            "current salary",
            "previous salary",
            "prior compensation",
        )
    )


def _ordinary_required_fallback(question: object) -> JsonPayload | None:
    """Resolve narrow campaign metadata without inventing consequential facts."""

    typed = cast(ApplicationQuestion, question)
    if typed.sensitive or not typed.required or _unsafe_fallback_category(typed):
        return None
    prompt = _normalized_question_text(typed)
    if any(marker in prompt for marker in ("how did you hear", "how did you find")):
        return _exact_control_value(typed, "Other")
    if any(
        marker in prompt
        for marker in ("career fair", "referred by", "employee referral", "were you referred")
    ):
        return _boolean_control_value(typed, False)
    if any(
        marker in prompt
        for marker in ("do you have experience", "have you worked with", "experience working")
    ):
        # A conservative negative never invents experience. It is used only
        # after verified deterministic mapping and before model generation.
        return _boolean_control_value(typed, False)
    return None


def _unsafe_fallback_category(question: ApplicationQuestion) -> bool:
    prompt = _normalized_question_text(question)
    return _model_answer_forbidden(question) or any(
        marker in prompt
        for marker in (
            "legal name",
            "full name",
            "preferred name",
            "date of birth",
            "email address",
            "phone number",
            "home address",
            "school",
            "college",
            "university",
            "degree",
            "graduation",
            "grade point",
            "gpa",
            "cgpa",
            "current employer",
            "employment history",
            "work experience",
            "job title",
            "employment date",
            "achievement",
            "award",
            "accomplishment",
        )
    )


def _normalized_question_text(question: ApplicationQuestion) -> str:
    return " ".join(
        f"{question.label} {question.help_text or ''} {question.stable_key}".casefold().split()
    )


def _sensitive_question_country(
    question: ApplicationQuestion,
    settings: NoPeSettings,
    location_hint: str,
) -> str | None:
    """Resolve the jurisdiction named by the form or job, never candidate residence.

    Authorization and sponsorship answers are properties of the target country's
    employment rules. Falling back to the candidate's current country can invert
    both answers on a foreign role, so ambiguous or absent jurisdiction fails
    closed instead.
    """

    configured = tuple(
        dict.fromkeys(
            (
                *settings.authorization.current_work_authorization_by_country,
                *settings.authorization.requires_sponsorship_by_country,
            )
        )
    )
    countries = countries_from_locations(
        (_normalized_question_text(question), location_hint),
        policy_countries=configured,
    )
    return countries[0] if len(countries) == 1 else None


def _country_policy_value[T](values: dict[str, T], country: str | None) -> T | None:
    if country is None:
        return None
    wanted = canonical_country(country)
    return next(
        (
            value
            for configured_country, value in values.items()
            if canonical_country(configured_country) == wanted
        ),
        None,
    )


def _school_match_key(value: str) -> str:
    normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())
    if normalized.startswith("iit "):
        normalized = f"indian institute of technology {normalized[4:]}"
    return normalized


def _exact_control_value(question: ApplicationQuestion, value: str) -> JsonPayload | None:
    if question.options:
        return _exact_option(question.options, value)
    if question.kind in {"select", "radio"}:
        return None
    return value


def _boolean_control_value(question: ApplicationQuestion, value: bool) -> JsonPayload | None:
    if question.kind == "checkbox" and not question.options:
        return value
    if question.options:
        return _exact_option(question.options, "Yes" if value else "No")
    if question.kind == "combobox":
        # Search-backed ATS comboboxes often expose no options until typed into.
        # The browser writer still requires one exact visible Yes/No match.
        return "Yes" if value else "No"
    if question.kind in {"select", "radio"}:
        return None
    return "Yes" if value else "No"


def _work_authorization_value(
    question: ApplicationQuestion,
    allowed: bool,
) -> JsonPayload | None:
    exact = _boolean_control_value(question, allowed)
    if exact is not None:
        return exact
    markers = (
        ("already have authorization", "authorized to work", "existing visa")
        if allowed
        else ("not authorized", "require visa sponsorship", "need sponsorship")
    )
    return next(
        (
            option
            for option in question.options
            if any(marker in option.casefold() for marker in markers)
        ),
        None,
    )


def _sponsorship_value(
    question: ApplicationQuestion,
    required: bool,
) -> JsonPayload | None:
    exact = _boolean_control_value(question, required)
    if exact is not None:
        return exact
    markers = (
        ("require visa sponsorship", "will require sponsorship", "need sponsorship")
        if required
        else ("do not require sponsorship", "will not require sponsorship")
    )
    return next(
        (
            option
            for option in question.options
            if any(marker in option.casefold() for marker in markers)
        ),
        None,
    )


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


def _status_option(options: tuple[str, ...], value: bool) -> str | None:
    exact = _option_value(options, value)
    if exact is not None and any(
        " ".join(option.casefold().split()) == exact.casefold() for option in options
    ):
        return exact
    markers = (
        ("yes,", "yes ", "i have", "i am a protected veteran")
        if value
        else (
            "no,",
            "no ",
            "do not have",
            "don't have",
            "not a protected veteran",
            "not a veteran",
            "not disabled",
        )
    )
    return next(
        (
            option
            for option in options
            if any(marker in " ".join(option.casefold().split()) for marker in markers)
        ),
        None,
    )


def _fit_prompt(inventory: _Inventory, resume_text: str, settings: NoPeSettings) -> str:
    if inventory.form_map is None:
        raise ValueError("fit prompt requires an inspected form")
    authorization_json = json.dumps(_authorization_context(settings), sort_keys=True)
    return (
        "Assess only from the supplied evidence. Do not invent missing candidate or job facts. "
        "This is a submit-disabled shadow evaluation. active_role means the page presents an open "
        "role. india_eligible means the stated location and legal conditions admit an Indian "
        "candidate, "
        "and student_eligible means the role admits the candidate's current student status. "
        "Score fit from 0 to 1 and keep each reason or evidence gap concise. Return an empty "
        "required_answers list; required questions are handled in separate bounded calls.\n\n"
        f"OPERATOR SEED: {inventory.seeded.seed.model_dump_json()}\n\n"
        f"VERIFIED AUTHORIZATION: {authorization_json}\n\n"
        f"VERIFIED RESUME TEXT (contact details redacted):\n{resume_text}\n\n"
        f"LIVE ATS PAGE TEXT:\n{inventory.page_text}"
    )


def _required_answers_prompt(
    inventory: _Inventory,
    resume_text: str,
    verified_context: str,
    settings: NoPeSettings,
    questions: Sequence[ApplicationQuestion],
    *,
    batch_number: int,
    batch_count: int,
) -> str:
    authorization_json = json.dumps(_authorization_context(settings), sort_keys=True)
    serialized_questions = [
        {
            "question_id": question.question_id,
            "label": question.label,
            "help_text": question.help_text,
            "kind": question.kind,
            "options": question.options,
        }
        for question in questions
    ]
    return (
        f"Answer required application questions batch {batch_number} of {batch_count}. "
        "Return at most one required_answers item for each supplied question and copy its exact "
        "question_id. Never return an ID that is not supplied. Select one exact listed option "
        "when options exist. Keep free-text answers concise and specific. Use only the verified "
        "resume and authorization context below for candidate facts; motivation may be reasoned "
        "from the role. Never invent identity, education, employment, achievements, work "
        "authorization, citizenship, legal status, demographics, or compensation history. Omit "
        "a question if a truthful answer is not supported. Do not answer legal attestations, "
        "consents, demographics, authorization, citizenship, or compensation-history questions; "
        "those are owned by deterministic policy.\n\n"
        f"OPERATOR SEED: {inventory.seeded.seed.model_dump_json()}\n\n"
        f"VERIFIED AUTHORIZATION: {authorization_json}\n\n"
        f"VERIFIED RESUME TEXT (contact details redacted):\n{resume_text}\n\n"
        "RELEVANT CANDIDATE CALIBRATION EXCERPTS (candidate-confirmed; contact details "
        "redacted):\n"
        f"{_relevant_context(verified_context, questions)}\n\n"
        f"ROLE PAGE CONTEXT:\n{inventory.page_text[:12_000]}\n\n"
        f"QUESTIONS IN THIS BATCH:\n{json.dumps(serialized_questions, sort_keys=True)}"
    )


def _authorization_context(settings: NoPeSettings) -> dict[str, object]:
    return {
        "citizenships": settings.authorization.citizenships,
        "work_authorization": settings.authorization.current_work_authorization_by_country,
        "sponsorship": settings.authorization.requires_sponsorship_by_country,
        "graduation_date": settings.candidate.graduation_date,
        "current_country": settings.candidate.current_country,
    }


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
    if seed.ats_kind is ATSKind.ASHBY:
        return {
            "id": seed.seed_id,
            "title": seed.role_title,
            "companyName": seed.company_name,
            "locationName": seed.location,
            "applicationUrl": seed.url,
            "isListed": True,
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


def _read_verified_context(settings: NoPeSettings) -> str:
    configured_path = settings.candidate.verified_context_path.strip()
    expected_sha256 = settings.candidate.verified_context_sha256.strip().casefold()
    if not configured_path and not expected_sha256:
        return ""
    if not configured_path or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("verified candidate context requires a path and SHA-256")
    path = Path(configured_path).expanduser().resolve(strict=True)
    payload = path.read_bytes()
    if len(payload) > 200_000:
        raise ValueError("verified candidate context exceeds the local size bound")
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if actual_sha256 != expected_sha256:
        raise ValueError("verified candidate context hash differs from configuration")
    text = payload.decode("utf-8")
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[EMAIL REDACTED]", text)
    return re.sub(r"(?<!\w)\+?\d[\d ()-]{8,}\d", "[PHONE REDACTED]", text)


def _relevant_context(
    verified_context: str,
    questions: Sequence[ApplicationQuestion],
    *,
    maximum_chars: int = 16_000,
) -> str:
    if not verified_context:
        return "No additional verified calibration context configured."
    query = " ".join(
        f"{question.label} {question.help_text or ''}" for question in questions
    ).casefold()
    query_tokens = {token for token in re.findall(r"[a-z0-9]+", query) if len(token) >= 4}
    expansions = {
        "grit": {"deadline", "failure", "debugging", "difficult", "challenge"},
        "ownership": {"ownership", "end", "complete", "responsibility"},
        "project": {
            "project",
            "distributed-systems-project",
            "rtsp",
            "ml-systems-project",
            "built",
        },
        "excites": {"motivation", "looking", "role", "systems", "reliability"},
        "proud": {"project", "achievement", "built", "ownership"},
    }
    for trigger, related in expansions.items():
        if trigger in query_tokens:
            query_tokens.update(related)
    chunks = tuple(
        chunk.strip()
        for chunk in re.split(r"(?m)(?=^\d+\.\s+\*\*)", verified_context)
        if chunk.strip()
    )
    ranked = sorted(
        chunks,
        key=lambda chunk: (
            -len(query_tokens.intersection(re.findall(r"[a-z0-9]+", chunk.casefold()))),
            len(chunk),
            chunk,
        ),
    )
    selected: list[str] = []
    used = 0
    for chunk in ranked:
        score = len(query_tokens.intersection(re.findall(r"[a-z0-9]+", chunk.casefold())))
        if score == 0:
            continue
        remaining = maximum_chars - used
        if remaining <= 0:
            break
        selected.append(chunk[:remaining])
        used += min(len(chunk), remaining)
    return "\n\n".join(selected) or verified_context[:maximum_chars]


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
    response_schema: str,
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
                response_schema=response_schema,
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
    if current is ApplicationState.FORM_FILLED and code == "CAPTCHA_INTERACTIVE_REQUIRED":
        return ApplicationState.SKIPPED_CAPTCHA
    if current is not ApplicationState.FORM_REVALIDATED:
        return None
    return {
        "REQUIRED_FIELD_UNKNOWN": ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
        "FORM_SIGNATURE_CHANGED": ApplicationState.SKIPPED_CHANGED_FORM,
        "FILL_VALIDATION_REJECTED": ApplicationState.SKIPPED_FILL_VALIDATION,
        "CAPTCHA_INTERACTIVE_REQUIRED": ApplicationState.SKIPPED_CAPTCHA,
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
