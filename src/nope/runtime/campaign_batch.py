from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pydantic import Field
from sqlalchemy import Engine

from nope.ats import FrozenFillPlan
from nope.browser import (
    BrowserManager,
    InMemoryFrozenPackageStore,
    NativePlaywrightSessionFactory,
)
from nope.config.settings import NoPeSettings
from nope.contracts.base import ContractModel
from nope.contracts.enums import ApplicationState, ATSKind, ReleaseState, RuntimeMode
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.contracts.runtime import RuntimeCapabilities
from nope.persistence.browser_sink import SqliteBrowserFailureSink
from nope.persistence.uow import UnitOfWork
from nope.ports.mail import MailGateway, VerificationMailRequest
from nope.providers.model import AzureCompatibleModelGateway
from nope.runtime.hashing import sha256_contract
from nope.runtime.pilot_batch import (
    _submit_current_form,
    _SystemClock,
    mark_email_code_entered,
    mark_email_code_received,
    resume_email_verification,
)
from nope.runtime.release_state import require_release_transition
from nope.runtime.shadow_batch import (
    ShadowBatchManifest,
    ShadowBatchOptions,
    ShadowJobResult,
    ShadowJobSeed,
    _assess_one,
    _complete_one,
    _failure_payload,
    _inventory_one,
    _model_totals,
    _read_resume,
    _read_verified_context,
    _seed_ledger,
    _write_private_json,
)


class CampaignManifest(ContractModel):
    version: int = 1
    jobs: tuple[ShadowJobSeed, ...] = Field(min_length=1, max_length=7_500)

    @classmethod
    def from_discovery_files(
        cls, paths: tuple[Path, ...], *, target: int | None = None
    ) -> CampaignManifest:
        jobs: list[ShadowJobSeed] = []
        seen: set[str] = set()
        seen_companies: set[str] = set()
        for path in paths:
            payload = json.loads(path.read_text(encoding="utf-8"))
            raw_jobs = payload.get("jobs") if isinstance(payload, dict) else None
            if not isinstance(raw_jobs, list):
                raise ValueError(f"discovery artifact has no jobs array: {path}")
            for raw in raw_jobs:
                if not isinstance(raw, dict):
                    continue
                url = raw.get("url")
                ats_value = raw.get("ats_kind")
                if not isinstance(url, str) or not isinstance(ats_value, str):
                    continue
                try:
                    ats_kind = ATSKind(ats_value)
                except ValueError:
                    continue
                if ats_kind not in {ATSKind.ASHBY, ATSKind.GREENHOUSE, ATSKind.LEVER}:
                    continue
                if not _supported_application_route(url, ats_kind):
                    continue
                identity_url = _queue_identity_url(url, ats_kind)
                if identity_url in seen:
                    continue
                title = str(raw.get("title") or "Software Engineering Role").strip()
                snippet = str(raw.get("snippet") or "").strip()
                source_id = str(raw.get("source_id") or hashlib.sha256(url.encode()).hexdigest())
                company, role = _split_title(title, url)
                if not _role_in_scope(role, company):
                    continue
                company_identity = " ".join(company.casefold().split())
                if company_identity in seen_companies:
                    continue
                jobs.append(
                    ShadowJobSeed(
                        seed_id=f"discovery-{source_id[:24]}",
                        ats_kind=ats_kind,
                        url=url,
                        company_name=company,
                        role_title=role,
                        location=snippet[:500] or "Location determined from live job page",
                    )
                )
                seen.add(identity_url)
                seen_companies.add(company_identity)
                if target is not None and len(jobs) >= target:
                    return cls(jobs=tuple(jobs))
        return cls(jobs=tuple(jobs))

    def excluding_urls(self, urls: frozenset[str]) -> CampaignManifest:
        excluded_identities = {_queue_identity_url(url, _ats_kind_from_url(url)) for url in urls}
        excluded_companies = {_queue_company_identity(url, _ats_kind_from_url(url)) for url in urls}
        return self.model_copy(
            update={
                "jobs": tuple(
                    job
                    for job in self.jobs
                    if _queue_identity_url(job.url, job.ats_kind) not in excluded_identities
                    and _queue_company_identity(job.url, job.ats_kind) not in excluded_companies
                )
            }
        )


class CampaignCheckpoint(ContractModel):
    version: int = 1
    release_id: str
    run_id: str
    next_index: int
    processed_count: int
    confirmed_count: int
    uncertain_count: int
    stopped: bool
    budget_exhausted: bool = False
    phase: str
    updated_at: datetime


class CampaignResult(ContractModel):
    run_id: str
    release_id: str
    database_url: str
    output_path: str
    queued_count: int
    processed_count: int
    confirmed_count: int
    uncertain_count: int
    stopped: bool
    budget_exhausted: bool
    phase: str
    model_call_count: int
    model_input_tokens: int
    model_output_tokens: int
    estimated_cost_usd: Decimal
    jobs: tuple[ShadowJobResult, ...]


@dataclass(frozen=True, slots=True)
class CampaignOptions:
    deployment: str
    resume_path: Path
    output_path: Path
    database_url: str
    reasoning_effort: str
    input_cost_per_million_usd: Decimal
    output_cost_per_million_usd: Decimal
    budget_hard_stop_usd: Decimal
    headed: bool = False
    persistent_profile_root: Path | None = None
    reuse_persistent_profile: bool = False
    verification_desk: bool = False
    email_poll_interval_seconds: int = 3
    email_timeout_seconds: int = 90
    assessment_concurrency: int = 20
    continue_after_uncertainty: bool = False

    def __post_init__(self) -> None:
        if not 1 <= self.assessment_concurrency <= 20:
            raise ValueError("assessment concurrency must be between 1 and 20")

    def shadow_options(self) -> ShadowBatchOptions:
        return ShadowBatchOptions(
            endpoint="model-gateway",
            deployment=self.deployment,
            resume_path=self.resume_path,
            output_path=self.output_path,
            database_url=self.database_url,
            concurrency=1,
            reasoning_effort=self.reasoning_effort,
            input_cost_per_million_usd=self.input_cost_per_million_usd,
            output_cost_per_million_usd=self.output_cost_per_million_usd,
        )


def build_campaign_release(
    *, settings: NoPeSettings, resume_path: Path, manifest: CampaignManifest
) -> RunRelease:
    resume_sha256, resume_text = _read_resume(resume_path)
    verified_context = _read_verified_context(settings)
    hashes = ReleaseHashes(
        config_sha256=settings.sha256(),
        dossier_sha256=hashlib.sha256(f"{resume_text}\n{verified_context}".encode()).hexdigest(),
        resume_sha256=resume_sha256,
        prompts_sha256=sha256_contract({"prompt": "campaign_fit_v1.1"}),
        code_contract_sha256=sha256_contract({"runtime": "campaign_batch_v1.1"}),
    )
    release_id = f"campaign-release-{uuid.uuid4().hex}"
    return RunRelease(
        release_id=release_id,
        version=time.time_ns(),
        state=ReleaseState.DRAFT,
        hashes=hashes,
        release_sha256=sha256_contract(
            {"release_id": release_id, "hashes": hashes, "manifest": manifest}
        ),
    )


async def execute_campaign(
    *,
    engine: Engine,
    settings: NoPeSettings,
    manifest: CampaignManifest,
    options: CampaignOptions,
    model_gateway: AzureCompatibleModelGateway,
    run_id: str,
    release: RunRelease,
    resume_from: CampaignCheckpoint | None = None,
    mail_gateway: MailGateway | None = None,
) -> CampaignResult:
    if settings.app_mode not in {RuntimeMode.PILOT.value, RuntimeMode.LIVE.value}:
        raise ValueError("campaign requires pilot or live mode")
    if not settings.submission_enabled:
        raise ValueError("campaign requires submission capability")
    capabilities = settings.capabilities(run_id=run_id, release=release, attended=True)
    if not capabilities.submission_allowed:
        raise ValueError("campaign submission capability was not granted")

    options.output_path.mkdir(parents=True, mode=0o700, exist_ok=True)
    options.output_path.chmod(0o700)
    resume_sha256, resume_text = _read_resume(options.resume_path)
    verified_context = _read_verified_context(settings)
    if resume_sha256 != release.hashes.resume_sha256:
        raise ValueError("resume hash differs from the campaign release")

    package_store = InMemoryFrozenPackageStore()
    session_factory = NativePlaywrightSessionFactory(
        headless=not options.headed,
        persistent_profile_root=options.persistent_profile_root,
        reuse_persistent_profile=options.reuse_persistent_profile,
    )
    browser = BrowserManager(
        session_factory=session_factory,
        package_store=package_store,
        failure_sink=SqliteBrowserFailureSink(engine),
        clock=_SystemClock(),
        policy_sha256=release.hashes.config_sha256,
    )
    results: list[ShadowJobResult] = []
    start_index = resume_from.next_index if resume_from is not None else 0
    confirmed = resume_from.confirmed_count if resume_from is not None else 0
    uncertain = resume_from.uncertain_count if resume_from is not None else 0
    stopped = False
    budget_exhausted = False
    phase = resume_from.phase if resume_from is not None else "pilot"
    browser_semaphore = asyncio.Semaphore(1 if options.reuse_persistent_profile else 4)
    model_semaphore = asyncio.Semaphore(options.assessment_concurrency)
    chunk_size = 1 if options.reuse_persistent_profile else options.assessment_concurrency
    # Azure's synchronous, IP-pinned HTTPS client runs through asyncio's
    # default executor. CPython would otherwise expose only 12 worker threads
    # on the target eight-core machine, even when 20 independent assessments
    # are admitted. The campaign owns this event loop in the CLI, so size its
    # executor to the explicitly bounded assessment concurrency.
    asyncio.get_running_loop().set_default_executor(
        ThreadPoolExecutor(
            max_workers=options.assessment_concurrency,
            thread_name_prefix="nope-assessment",
        )
    )
    try:
        for chunk_start in range(start_index, len(manifest.jobs), chunk_size):
            chunk = manifest.jobs[chunk_start : chunk_start + chunk_size]
            spent_usd = Decimal(_model_totals(engine, run_id)[3]) / Decimal(1_000_000)
            call_reserve_usd = _reserved_model_call_cost(options)
            remaining_usd = max(options.budget_hard_stop_usd - spent_usd, Decimal(0))
            affordable_calls = int(remaining_usd // call_reserve_usd)
            budget_limited_chunk = affordable_calls < len(chunk)
            if affordable_calls <= 0:
                stopped = True
                budget_exhausted = True
                break
            if budget_limited_chunk:
                chunk = chunk[:affordable_calls]
            batch = ShadowBatchManifest(jobs=chunk)
            seeded_jobs = _seed_ledger(
                engine=engine,
                manifest=batch,
                release=release,
                run_id=run_id,
                resume_sha256=resume_sha256,
                settings=settings,
                mode=RuntimeMode.PILOT if phase == "pilot" else RuntimeMode.LIVE,
                insert_release=False,
                insert_run=chunk_start == 0 and resume_from is None,
            )
            inventories = await asyncio.gather(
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
            assessed_jobs = await asyncio.gather(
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

            for offset, assessed in enumerate(assessed_jobs):
                index = chunk_start + offset
                filled_plan: FrozenFillPlan | None = None
                verification_requested_at: datetime | None = None

                async def submit_filled(
                    manager: BrowserManager,
                    browser_run_id: str,
                    plan: FrozenFillPlan,
                    item: object,
                    runtime_capabilities: RuntimeCapabilities,
                ) -> tuple[str, str | None]:
                    nonlocal filled_plan, verification_requested_at
                    del item
                    filled_plan = plan
                    verification_requested_at = datetime.now(UTC)
                    return await _submit_current_form(
                        engine=engine,
                        manager=manager,
                        browser_run_id=browser_run_id,
                        plan=plan,
                        capabilities=runtime_capabilities,
                        run_id=run_id,
                        output_path=options.output_path,
                    )

                result = await _complete_one(
                    engine=engine,
                    browser=browser,
                    package_store=package_store,
                    semaphore=browser_semaphore,
                    item=assessed,
                    settings=settings,
                    release=release,
                    resume_path=options.resume_path,
                    capabilities=capabilities,
                    output_path=options.output_path,
                    run_id=run_id,
                    post_fill=submit_filled,
                )
                if result.status == "email_verification_required":
                    browser_run_id = assessed.inventory.browser_run_id
                    if browser_run_id is None or filled_plan is None:
                        stopped = True
                    else:
                        code_entered = False
                        code_received_recorded = False
                        if mail_gateway is not None:
                            verification = await mail_gateway.wait_for_greenhouse_code(
                                VerificationMailRequest(
                                    application_id=(assessed.inventory.seeded.application_id),
                                    requested_at=(verification_requested_at or datetime.now(UTC)),
                                    timeout_seconds=options.email_timeout_seconds,
                                    poll_interval_seconds=options.email_poll_interval_seconds,
                                )
                            )
                            if verification is not None:
                                mark_email_code_received(
                                    engine=engine,
                                    run_id=run_id,
                                    application_id=(assessed.inventory.seeded.application_id),
                                )
                                code_received_recorded = True
                                code = verification.reveal_once()
                                try:
                                    code_entered = await browser.enter_email_verification_code(
                                        browser_run_id,
                                        assessed.inventory.seeded.application_id,
                                        code,
                                    )
                                finally:
                                    code = ""
                        if not code_entered and options.verification_desk:
                            await asyncio.to_thread(
                                input,
                                "EMAIL_VERIFICATION_REQUIRED: enter the newest code in the "
                                "visible browser field, then press Enter here without clicking "
                                "submit: ",
                            )
                            code_entered = await browser.email_verification_ready(
                                browser_run_id,
                                assessed.inventory.seeded.application_id,
                            )
                            if code_entered and not code_received_recorded:
                                mark_email_code_received(
                                    engine=engine,
                                    run_id=run_id,
                                    application_id=(assessed.inventory.seeded.application_id),
                                )
                                code_received_recorded = True
                        if not code_entered:
                            stopped = True
                            with UnitOfWork(engine) as ledger:
                                ledger.finish_browser_run(
                                    browser_run_id,
                                    end_state=_application_state(
                                        engine, assessed.inventory.seeded.application_id
                                    ),
                                    form_signature=(
                                        assessed.inventory.form_map.form_signature
                                        if assessed.inventory.form_map
                                        else None
                                    ),
                                    ended_at=datetime.now(UTC),
                                    result="email_verification_required",
                                    error_code="EMAIL_VERIFICATION_TIMEOUT",
                                )
                            await browser.close_run(browser_run_id)
                        else:
                            mark_email_code_entered(
                                engine=engine,
                                run_id=run_id,
                                application_id=assessed.inventory.seeded.application_id,
                            )
                            resumed_status, resumed_error = await resume_email_verification(
                                engine=engine,
                                manager=browser,
                                browser_run_id=browser_run_id,
                                plan=filled_plan,
                                capabilities=capabilities,
                                run_id=run_id,
                                output_path=options.output_path,
                            )
                            result = result.model_copy(
                                update={"status": resumed_status, "error_code": resumed_error}
                            )
                            final_artifact_paths: tuple[str, ...] = ()
                            if resumed_status in {
                                "email_verification_required",
                                "submission_uncertain",
                            }:
                                artifact_stem = (
                                    "diagnostic-final-verification-"
                                    f"{assessed.inventory.seeded.seed.seed_id}"
                                )
                                final_artifact_paths = tuple(
                                    str(options.output_path / f"{artifact_stem}.{suffix}")
                                    for suffix in ("png", "html", "json")
                                )
                                await browser.capture_diagnostic(
                                    browser_run_id,
                                    assessed.inventory.seeded.application_id,
                                    screenshot_path=final_artifact_paths[0],
                                    dom_path=final_artifact_paths[1],
                                    metadata_path=final_artifact_paths[2],
                                )
                            if resumed_status == "email_verification_required":
                                stopped = True
                            with UnitOfWork(engine) as ledger:
                                ledger.finish_browser_run(
                                    browser_run_id,
                                    end_state=_application_state(
                                        engine, assessed.inventory.seeded.application_id
                                    ),
                                    form_signature=(
                                        assessed.inventory.form_map.form_signature
                                        if assessed.inventory.form_map
                                        else None
                                    ),
                                    ended_at=datetime.now(UTC),
                                    result=resumed_status,
                                    error_code=resumed_error,
                                    artifact_paths=final_artifact_paths,
                                )
                            await browser.close_run(browser_run_id)
                results.append(result)
                if result.status == "submitted_confirmed":
                    confirmed += 1
                elif result.status == "submission_uncertain":
                    uncertain += 1
                    stopped = not options.continue_after_uncertainty

                if budget_limited_chunk and offset == len(assessed_jobs) - 1:
                    stopped = True
                    budget_exhausted = True

                if confirmed == 3 and phase == "pilot":
                    require_release_transition(
                        ReleaseState.PILOT_IN_PROGRESS, ReleaseState.PILOT_APPROVED
                    )
                    with UnitOfWork(engine, run_id=run_id) as ledger:
                        ledger.transition_release(
                            release.release_id,
                            from_state=ReleaseState.PILOT_IN_PROGRESS,
                            to_state=ReleaseState.PILOT_APPROVED,
                            occurred_at=datetime.now(UTC),
                        )
                        release = ledger.get_release(release.release_id)
                    phase = "live"
                    live_settings = settings.model_copy(update={"app_mode": RuntimeMode.LIVE.value})
                    capabilities = live_settings.capabilities(
                        run_id=run_id, release=release, attended=True
                    )
                    settings = live_settings
                    model_gateway = model_gateway.with_capabilities(capabilities)

                checkpoint = CampaignCheckpoint(
                    release_id=release.release_id,
                    run_id=run_id,
                    next_index=index + 1,
                    processed_count=start_index + len(results),
                    confirmed_count=confirmed,
                    uncertain_count=uncertain,
                    stopped=stopped,
                    budget_exhausted=budget_exhausted,
                    phase=phase,
                    updated_at=datetime.now(UTC),
                )
                _write_private_json(
                    options.output_path / "checkpoint.json",
                    checkpoint.model_dump(mode="json"),
                )
                _write_private_json(
                    options.output_path / "failed-responses.json",
                    _failure_payload(engine, run_id),
                )
                if stopped:
                    break
            if stopped:
                break
    finally:
        await session_factory.close()

    totals = _model_totals(engine, run_id)
    campaign_result = CampaignResult(
        run_id=run_id,
        release_id=release.release_id,
        database_url=options.database_url,
        output_path=str(options.output_path),
        queued_count=len(manifest.jobs),
        processed_count=start_index + len(results),
        confirmed_count=confirmed,
        uncertain_count=uncertain,
        stopped=stopped,
        budget_exhausted=budget_exhausted,
        phase=phase,
        model_call_count=totals[0],
        model_input_tokens=totals[1],
        model_output_tokens=totals[2],
        estimated_cost_usd=Decimal(totals[3]) / Decimal(1_000_000),
        jobs=tuple(results),
    )
    _write_private_json(
        options.output_path / "summary.json", campaign_result.model_dump(mode="json")
    )
    with UnitOfWork(engine, run_id=run_id) as ledger:
        ledger.finish_run(
            run_id,
            ended_at=datetime.now(UTC),
            result="campaign_stopped" if stopped else "campaign_complete",
            counters={
                "queued": len(manifest.jobs),
                "processed": start_index + len(results),
                "confirmed": confirmed,
                "uncertain": uncertain,
                "budget_exhausted": budget_exhausted,
            },
        )
    return campaign_result


def _split_title(title: str, url: str) -> tuple[str, str]:
    cleaned = title.removeprefix("Job Application for ").strip()
    if " @ " in cleaned:
        role, company = cleaned.rsplit(" @ ", 1)
        return company.strip(), role.strip()
    if " at " in cleaned:
        role, company = cleaned.rsplit(" at ", 1)
        return company.strip(), role.strip()
    parts = [unquote(part) for part in urlsplit(url).path.split("/") if part]
    company = parts[0].replace("-", " ").strip().title() if parts else "Unknown company"
    return company, cleaned or "Software Engineering Role"


def _queue_identity_url(url: str, ats_kind: ATSKind) -> str:
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    if ats_kind is ATSKind.ASHBY and path.casefold().endswith("/application"):
        path = path[: -len("/application")]
    if ats_kind is ATSKind.LEVER and path.casefold().endswith("/apply"):
        path = path[: -len("/apply")]
    netloc = parsed.netloc
    if ats_kind is ATSKind.GREENHOUSE and (parsed.hostname or "").casefold() in {
        "boards.greenhouse.io",
        "job-boards.greenhouse.io",
    }:
        netloc = "job-boards.greenhouse.io"
    return (
        parsed._replace(
            netloc=netloc,
            path=path,
            query="",
            fragment="",
        )
        .geturl()
        .casefold()
    )


def _queue_company_identity(url: str, ats_kind: ATSKind) -> str:
    """Return the ATS board identity used for cross-run company exclusion."""

    del ats_kind
    parts = [unquote(part).strip().casefold() for part in urlsplit(url).path.split("/") if part]
    if not parts:
        raise ValueError(f"ATS URL has no company identity: {url}")
    return parts[0]


def _supported_application_route(url: str, ats_kind: ATSKind) -> bool:
    """Reject ATS board/search roots that do not identify one concrete job."""

    parts = [unquote(part) for part in urlsplit(url).path.split("/") if part]
    if ats_kind is ATSKind.GREENHOUSE:
        normalized = tuple(part.casefold() for part in parts)
        try:
            jobs_index = normalized.index("jobs")
        except ValueError:
            return False
        return jobs_index + 1 < len(parts) and bool(parts[jobs_index + 1].strip())
    return len(parts) >= 2 and bool(parts[1].strip())


def _role_in_scope(role: str, company: str) -> bool:
    normalized = f"{role} {company}".casefold()
    excluded = re.compile(
        r"\b(?:staff|principal|lead|manager|director|head|vp|vice president|"
        r"senior|sr\.?|architect|quantitative|quant|trading|sales engineer|"
        r"data analyst)\b"
    )
    return excluded.search(normalized) is None


def _ats_kind_from_url(url: str) -> ATSKind:
    host = (urlsplit(url).hostname or "").casefold()
    if host == "jobs.ashbyhq.com":
        return ATSKind.ASHBY
    if host == "jobs.lever.co":
        return ATSKind.LEVER
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"}:
        return ATSKind.GREENHOUSE
    raise ValueError(f"excluded URL is not a supported ATS identity: {url}")


def _application_state(engine: Engine, application_id: str) -> ApplicationState:
    with UnitOfWork(engine) as ledger:
        return ledger.current_state(application_id)


def _reserved_model_call_cost(options: CampaignOptions) -> Decimal:
    """Conservative admission reserve for one structured assessment call.

    The live prompt is bounded operationally to substantially less than 50k input
    tokens and the transport caps output at 4k. Reserving both ceilings before a
    concurrent chunk prevents the paid-call ledger from crossing the hard stop.
    """

    input_reserve = options.input_cost_per_million_usd * Decimal(50_000)
    output_reserve = options.output_cost_per_million_usd * Decimal(4_000)
    reserve = (input_reserve + output_reserve) / Decimal(1_000_000)
    return max(reserve, Decimal("0.01"))
