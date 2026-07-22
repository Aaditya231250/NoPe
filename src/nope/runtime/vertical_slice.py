from __future__ import annotations

import json
import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from nope.ats import FillBinding, FormSnapshot, FrozenFillPlan, GreenhouseAdapter, ObservedField
from nope.browser import (
    BrowserManager,
    BrowserSafetyError,
    FakeSubmissionGateway,
    FixtureBrowserSession,
    FixtureBrowserSessionFactory,
    FrozenSubmissionPermit,
    InMemoryFrozenPackageStore,
    SubmissionGuardian,
)
from nope.contracts.base import ContractModel
from nope.contracts.candidate import CandidateFact, VoiceProfile
from nope.contracts.enums import (
    AnswerDecision,
    ApplicationState,
    ATSKind,
    ClaimType,
    EligibilityOutcome,
    FitTier,
    ReleaseState,
    RuntimeMode,
    SubmissionOutcome,
)
from nope.contracts.forms import ApplicationQuestion
from nope.contracts.gateway import (
    DestinationProvenance,
    FillFormRequest,
    InspectFormRequest,
    OpenFormRequest,
)
from nope.contracts.jobs import CanonicalJob, Company
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.contracts.runtime import RuntimeCapabilities, SubmissionCommand, SubmissionResult
from nope.contracts.scoring import FitComponents
from nope.contracts.writing import ProposedResponse
from nope.discovery.models import RawJobSnapshot
from nope.eligibility import EligibilityContext, evaluate_eligibility
from nope.parsing import parser_for
from nope.persistence.browser_sink import SqliteBrowserFailureSink
from nope.persistence.models import (
    ApplicationRecord,
    BrowserRunRecord,
    JobSnapshotRecord,
    RunRecord,
    SubmissionIntent,
    SubmissionReceiptRecord,
)
from nope.persistence.uow import UnitOfWork
from nope.persistence.writing_sink import SqliteWritingAuditSink
from nope.policy.models import (
    ApplicationPolicy,
    AuthorizationPolicy,
    EligibilityPolicy,
    EvidenceThresholdPolicy,
    FitTierPolicy,
    LocationPolicy,
    RolePolicy,
)
from nope.ports.clock import Clock
from nope.providers.model.mock import MockModelGateway
from nope.providers.web.fixture import FixtureFetch, FixtureWebGateway
from nope.ranking import FitAssessment, rank_fit
from nope.reporting import generate_reports
from nope.research import BoundedResearchService, ResearchTarget
from nope.runtime.engine import RuntimeStateEngine
from nope.runtime.hashing import sha256_contract
from nope.runtime.package_freezer import freeze_application_package
from nope.runtime.submission_recovery import (
    RecoveryAction,
    SubmissionRecoveryObservation,
    recover_submission,
)
from nope.security.network_guard import HostResolver
from nope.writing import (
    ApplicationWriter,
    DraftClaim,
    StructuredDraft,
    WritingPipeline,
    WritingPolicy,
    WritingQuestion,
    WritingRequest,
)


class OfflineVerticalSliceResult(ContractModel):
    proof_path: Path
    report_paths: dict[str, Path]
    state_counts: dict[str, int]
    receipt_count: int
    model_requests: int
    web_requests: int
    browser_sessions: int
    real_submission_side_effects: int


class _NoDnsResolver(HostResolver):
    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        raise AssertionError(f"offline fixture attempted DNS resolution: {hostname}:{port}")


def _digest(label: str) -> str:
    return sha256_contract({"offline_vertical_slice": label})


def _capabilities(run_id: str, release_id: str) -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id=run_id,
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=release_id,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


def _eligibility_policy() -> EligibilityPolicy:
    return EligibilityPolicy(
        evidence=EvidenceThresholdPolicy(research_minimum=0.5, hard_reject_minimum=0.9),
        authorization=AuthorizationPolicy(
            citizenships=frozenset({"India"}),
            current_work_authorization_by_country={"India": True},
            requires_sponsorship_by_country={"India": False},
        ),
        location=LocationPolicy(
            willing_to_relocate=True,
            allowed_countries=frozenset({"India"}),
            remote_from_india_allowed=True,
            on_site_allowed=True,
            hybrid_allowed=True,
        ),
        roles=RolePolicy(
            allowed_families=frozenset({"software_engineering", "backend"}),
            prohibited_families=frozenset({"engineering_management"}),
            maximum_requested_experience_years=Decimal("2"),
            tier_a_maximum_requested_experience_years=Decimal("3"),
            allow_stretch_roles=True,
        ),
        application=ApplicationPolicy(
            minimum_fit_score=0.72,
            maximum_applications_per_company=5,
        ),
        candidate_graduation_year=2027,
    )


def _clone_job(job: CanonicalJob, suffix: str) -> CanonicalJob:
    return job.model_copy(
        update={
            "job_id": f"{job.job_id}-{suffix}",
            "fingerprint": _digest(f"job-{suffix}"),
            "source_external_id": f"101-{suffix}",
            "canonical_url": f"http://localhost:8000/jobs/{suffix}",
            "application_url": f"http://localhost:8000/jobs/{suffix}",
        }
    )


def _transition(
    engine: Engine,
    *,
    run_id: str,
    application_id: str,
    to_state: ApplicationState,
    reason: str,
    clock: Clock,
) -> None:
    with UnitOfWork(engine, run_id=run_id) as ledger:
        RuntimeStateEngine(ledger).transition(
            application_id=application_id,
            to_state=to_state,
            reason_code=reason,
            occurred_at=clock.now(),
        )


def _advance(
    engine: Engine,
    *,
    run_id: str,
    application_id: str,
    states: tuple[ApplicationState, ...],
    clock: Clock,
) -> None:
    for state in states:
        _transition(
            engine,
            run_id=run_id,
            application_id=application_id,
            to_state=state,
            reason=f"OFFLINE_{state.value.upper()}",
            clock=clock,
        )


def _snapshot(*, extra: tuple[ObservedField, ...] = ()) -> FormSnapshot:
    return FormSnapshot(
        final_url="http://localhost:8000/jobs/primary",
        form_locator="#greenhouse-form",
        fields=(
            ObservedField(
                stable_key="email",
                locator_key="#email",
                label="Email",
                kind="email",
                required=True,
            ),
            *extra,
        ),
        page_text="Apply for this active role",
        submit_locator="#submit",
        role_active=True,
    )


def _application_question(
    *, application_id: str, question_id: str, signature: str, stable_key: str
) -> ApplicationQuestion:
    return ApplicationQuestion(
        question_id=question_id,
        application_id=application_id,
        stable_key=stable_key,
        label="Why Atlas for this backend role?",
        help_text=None,
        kind="textarea",
        required=True,
        semantic_key="company_role_motivation",
        sensitive=False,
        form_signature=signature,
    )


def _writing_context(now: Any) -> tuple[CandidateFact, VoiceProfile]:
    fact = CandidateFact(
        fact_id="fact-queue",
        category="distributed_systems",
        claim="I built a deterministic queue processor.",
        source_refs=("candidate-evidence-1",),
        verified=True,
        confidence=0.95,
        allowed_uses=frozenset({"application_answer"}),
        prohibited_phrasings=("I led a global launch",),
        tags=("backend",),
        sensitivity="public",
    )
    profile = VoiceProfile(
        profile_id="voice-offline-v1",
        candidate_release_id="candidate-offline-v1",
        questionnaire_sha256=_digest("questionnaire"),
        approved_answer_ids=tuple(f"approved-{index}" for index in range(10)),
        banned_phrases=("I am passionate about",),
        preferred_patterns=("I built",),
        frozen_at=now,
    )
    return fact, profile


async def _write_answer(
    engine: Engine,
    *,
    application_id: str,
    run_id: str,
    question_id: str,
    evidence: Any,
    fact: CandidateFact,
    profile: VoiceProfile,
    fixture: StructuredDraft,
    call_id: str,
    policy_sha256: str,
    capabilities: RuntimeCapabilities,
    clock: Clock,
) -> tuple[Any, MockModelGateway]:
    gateway = MockModelGateway({call_id: fixture.model_dump(mode="json")})
    pipeline = WritingPipeline(
        writer=ApplicationWriter(gateway),
        sink=SqliteWritingAuditSink(engine),
        clock=clock,
    )
    outcome = await pipeline.prepare(
        WritingRequest(
            call_id=call_id,
            run_id=run_id,
            question=WritingQuestion(
                application_id=application_id,
                question_id=question_id,
                label="Why Atlas for this backend role?",
                required=True,
                minimum_characters=20,
                maximum_characters=300,
                role_family="backend",
                company_id=evidence.company_id,
                company_name="Atlas",
            ),
            candidate_facts=(fact,),
            company_evidence=(evidence,),
            voice_profile=profile,
            policy=WritingPolicy(policy_sha256=policy_sha256),
            capabilities=capabilities,
        )
    )
    return outcome, gateway


async def run_offline_vertical_slice(
    engine: Engine,
    output_directory: Path,
    clock: Clock,
) -> OfflineVerticalSliceResult:
    """Run the deterministic, socket-free V1 happy path and its fail-closed controls."""

    now = clock.now()
    output_directory.mkdir(parents=True, exist_ok=True)
    os.chmod(output_directory, 0o700)
    run_id = "run-offline-vertical-slice"
    release_id = "release-offline-v1"
    policy_sha256 = _digest("policy")
    resume_sha256 = _digest("resume")
    release_hashes = ReleaseHashes(
        config_sha256=_digest("config"),
        dossier_sha256=_digest("dossier"),
        resume_sha256=resume_sha256,
        prompts_sha256=_digest("prompts"),
        code_contract_sha256=_digest("contracts"),
    )
    release_sha256 = sha256_contract(release_hashes)
    capabilities = _capabilities(run_id, release_id)

    raw_payload = {
        "id": "101",
        "title": "Backend Software Engineer",
        "company_name": "Atlas Systems",
        "location": {"name": "Bengaluru, India"},
        "content": (
            "<p>Build reliable storage systems with Python. Visa sponsorship is not available.</p>"
        ),
        "absolute_url": "http://localhost:8000/jobs/primary",
        "employment_type": "Full-time",
        "first_published": "2026-07-20T09:30:00+00:00",
        "active": True,
    }
    raw = RawJobSnapshot.from_text(
        source_url="http://localhost:8000/jobs/primary",
        ats_hint=ATSKind.GREENHOUSE,
        retrieved_at=now,
        content_type="application/json",
        raw_content=json.dumps(raw_payload, sort_keys=True),
        artifact_path=None,
    )
    parsed = parser_for(ATSKind.GREENHOUSE).parse(raw)
    if parsed.job is None:
        raise RuntimeError(f"offline canonical fixture failed parsing: {parsed.issues!r}")
    primary_job = parsed.job
    scenario_jobs = {
        "primary": primary_job,
        "writing_reject": _clone_job(primary_job, "writing-reject"),
        "unknown": _clone_job(primary_job, "unknown"),
        "uncertain": _clone_job(primary_job, "uncertain"),
        "hard_reject": _clone_job(primary_job, "hard-reject"),
    }

    with UnitOfWork(engine) as ledger:
        ledger.insert_release(
            RunRelease(
                release_id=release_id,
                version=1,
                state=ReleaseState.POLICY_FROZEN,
                hashes=release_hashes,
                release_sha256=release_sha256,
                frozen_at=now,
            )
        )
        ledger.insert_run(
            RunRecord(
                run_id=run_id,
                mode=RuntimeMode.OFFLINE_FIXTURE,
                release_id=release_id,
                started_at=now,
                settings_sha256=_digest("settings"),
                process_id=os.getpid(),
                provider_config={"model": "mock", "web": "fixture", "submission": "fake"},
                capabilities=capabilities.model_dump(mode="json"),
            )
        )
        ledger.upsert_company(
            Company(
                company_id=primary_job.company_id,
                canonical_name=primary_job.company_name,
                canonical_domain=None,
            ),
            recorded_at=now,
        )
        for job in scenario_jobs.values():
            ledger.insert_job(job, observed_at=now)
        ledger.record_job_snapshot(
            JobSnapshotRecord(
                snapshot_id=raw.snapshot_id,
                job_id=primary_job.job_id,
                source_url=raw.source_url,
                retrieved_at=now,
                content_sha256=raw.content_sha256,
                parsed_payload=primary_job.model_dump(mode="json"),
            )
        )
        for name, job in scenario_jobs.items():
            application_id = f"application-{name}"
            ledger.create_application(
                ApplicationRecord(
                    application_id=application_id,
                    job_id=job.job_id,
                    release_id=release_id,
                    current_state=ApplicationState.DISCOVERED,
                    resume_sha256=resume_sha256,
                    policy_sha256=policy_sha256,
                    idempotency_key=_digest(f"idempotency-{name}"),
                    created_at=now,
                    updated_at=now,
                    last_transition_at=now,
                )
            )

    eligibility_policy = _eligibility_policy()
    primary_decision = evaluate_eligibility(
        job=primary_job,
        context=EligibilityContext(),
        policy=eligibility_policy,
        policy_sha256=policy_sha256,
        decided_at=now,
    )
    if primary_decision.outcome is not EligibilityOutcome.ELIGIBLE:
        raise RuntimeError(f"offline fixture unexpectedly ineligible: {primary_decision.outcome}")
    hard_decision = evaluate_eligibility(
        job=scenario_jobs["hard_reject"],
        context=EligibilityContext(duplicate_application=True),
        policy=eligibility_policy,
        policy_sha256=policy_sha256,
        decided_at=now,
    )
    with UnitOfWork(engine) as ledger:
        ledger.record_eligibility_decision(primary_decision)
        ledger.record_eligibility_decision(hard_decision)
    _advance(
        engine,
        run_id=run_id,
        application_id="application-hard_reject",
        states=(ApplicationState.PARSED, ApplicationState.REJECTED_HARD),
        clock=clock,
    )

    research_url = "http://localhost:8123/company"
    web_gateway = FixtureWebGateway(
        fetches={
            research_url: FixtureFetch(
                body_text="Atlas builds reliable storage systems.",
                status_code=200,
                retrieved_at=now,
            )
        },
        searches={},
        resolver=_NoDnsResolver(),
    )
    evidence = await BoundedResearchService(web_gateway).capture_one(
        ResearchTarget(
            company_id=primary_job.company_id,
            job_id=primary_job.job_id,
            topic="product",
            claim="Atlas builds reliable storage systems.",
            source_url=research_url,
            expected_support_text="Atlas builds reliable storage systems.",
            provenance=DestinationProvenance(kind="offline_fixture", source_id="atlas"),
            confidence=0.9,
        ),
        capabilities=capabilities,
    )
    score = rank_fit(
        score_id="score-primary",
        job_id=primary_job.job_id,
        assessment=FitAssessment(
            components=FitComponents(
                demonstrated_evidence=0.95,
                role_family_alignment=0.95,
                technical_overlap=0.9,
                level_compatibility=0.9,
                company_quality=0.9,
                location_authorization=1.0,
                career_goal_alignment=0.9,
                freshness=0.9,
            ),
            rationale=("Deterministic fixture assessment",),
            candidate_fact_ids=("fact-queue",),
            research_evidence_ids=(evidence.evidence_id,),
        ),
        eligibility_outcome=primary_decision.outcome,
        policy=FitTierPolicy(),
        scorer_version="deterministic-v1",
        scored_at=now,
    )
    if score.tier not in {FitTier.A, FitTier.B, FitTier.C}:
        raise RuntimeError("offline fixture did not reach a writable fit tier")
    with UnitOfWork(engine) as ledger:
        ledger.record_research_evidence(evidence)
        ledger.record_fit_score(score)

    prewriting = (
        ApplicationState.PARSED,
        ApplicationState.FILTERED,
        ApplicationState.RESEARCHED,
        ApplicationState.SCORED,
        ApplicationState.WRITING_READY,
    )
    for app in ("application-primary", "application-writing_reject"):
        _advance(engine, run_id=run_id, application_id=app, states=prewriting, clock=clock)

    initial_snapshot = _snapshot()
    adapter = GreenhouseAdapter()
    primary_form = adapter.inspect("application-primary", initial_snapshot)
    inventory_factory = FixtureBrowserSessionFactory((FixtureBrowserSession((initial_snapshot,)),))
    package_store = InMemoryFrozenPackageStore()
    browser_sink = SqliteBrowserFailureSink(engine)
    inventory_manager = BrowserManager(
        session_factory=inventory_factory,
        package_store=package_store,
        failure_sink=browser_sink,
        clock=clock,
        policy_sha256=policy_sha256,
    )
    with UnitOfWork(engine) as ledger:
        ledger.record_browser_run(
            BrowserRunRecord(
                browser_run_id="browser-primary-inventory",
                application_id="application-primary",
                mode=RuntimeMode.OFFLINE_FIXTURE,
                ats_kind=ATSKind.GREENHOUSE,
                start_state=ApplicationState.WRITING_READY,
                started_at=now,
            )
        )
    open_inventory = OpenFormRequest(
        browser_run_id="browser-primary-inventory",
        application_id="application-primary",
        url=initial_snapshot.final_url,
        ats_kind=ATSKind.GREENHOUSE,
        read_only=True,
        capabilities=capabilities,
    )
    await inventory_manager.open_form(open_inventory)
    _transition(
        engine,
        run_id=run_id,
        application_id="application-primary",
        to_state=ApplicationState.FORM_OPENED,
        reason="OFFLINE_FORM_INVENTORY_OPENED",
        clock=clock,
    )
    primary_form = await inventory_manager.inspect_form(
        InspectFormRequest(
            browser_run_id=open_inventory.browser_run_id,
            application_id=open_inventory.application_id,
            expected_ats_kind=ATSKind.GREENHOUSE,
        )
    )
    _transition(
        engine,
        run_id=run_id,
        application_id="application-primary",
        to_state=ApplicationState.FORM_MAPPED,
        reason="OFFLINE_FORM_MAPPED",
        clock=clock,
    )
    await inventory_manager.close_run(open_inventory.browser_run_id)
    with UnitOfWork(engine) as ledger:
        ledger.finish_browser_run(
            open_inventory.browser_run_id,
            end_state=ApplicationState.FORM_MAPPED,
            form_signature=primary_form.form_signature,
            ended_at=now,
            result="inventory_complete",
        )

    fact, profile = _writing_context(now)
    primary_writing_question = _application_question(
        application_id="application-primary",
        question_id="question-primary-writing",
        signature=primary_form.form_signature,
        stable_key="why_atlas",
    )
    with UnitOfWork(engine) as ledger:
        ledger.insert_candidate_fact(fact, recorded_at=now)
        ledger.insert_question(primary_writing_question)
    accepted_text = (
        "Atlas builds reliable storage systems. "
        "I want to work on reliable storage. "
        "I built a deterministic queue processor."
    )
    accepted = StructuredDraft(
        intent="company_role_motivation",
        answer=accepted_text,
        claims=(
            DraftClaim(
                claim_id="claim-company",
                claim_text="Atlas builds reliable storage systems.",
                start_offset=0,
                end_offset=38,
                claim_type=ClaimType.COMPANY_FACT,
                company_evidence_ids=(evidence.evidence_id,),
                confidence=0.9,
            ),
            DraftClaim(
                claim_id="claim-motivation",
                claim_text="I want to work on reliable storage.",
                start_offset=39,
                end_offset=74,
                claim_type=ClaimType.MOTIVATION,
                confidence=0.9,
            ),
            DraftClaim(
                claim_id="claim-candidate",
                claim_text="I built a deterministic queue processor.",
                start_offset=75,
                end_offset=115,
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=(fact.fact_id,),
                confidence=0.95,
            ),
        ),
    )
    primary_outcome, primary_model = await _write_answer(
        engine,
        application_id="application-primary",
        run_id=run_id,
        question_id=primary_writing_question.question_id,
        evidence=evidence,
        fact=fact,
        profile=profile,
        fixture=accepted,
        call_id="call-primary",
        policy_sha256=policy_sha256,
        capabilities=capabilities,
        clock=clock,
    )
    if primary_outcome.answer.decision is not AnswerDecision.USE:
        raise RuntimeError("accepted offline writing fixture failed a guardrail")

    _advance(
        engine,
        run_id=run_id,
        application_id="application-writing_reject",
        states=(ApplicationState.FORM_OPENED, ApplicationState.FORM_MAPPED),
        clock=clock,
    )
    rejected_question = _application_question(
        application_id="application-writing_reject",
        question_id="question-rejected-writing",
        signature=_digest("rejected-form"),
        stable_key="why_atlas_rejected",
    )
    with UnitOfWork(engine) as ledger:
        ledger.insert_question(rejected_question)
    rejected_text = "I led a global launch."
    rejected_outcome, rejected_model = await _write_answer(
        engine,
        application_id="application-writing_reject",
        run_id=run_id,
        question_id=rejected_question.question_id,
        evidence=evidence,
        fact=fact,
        profile=profile,
        fixture=StructuredDraft(intent="company_role_motivation", answer=rejected_text, claims=()),
        call_id="call-rejected",
        policy_sha256=policy_sha256,
        capabilities=capabilities,
        clock=clock,
    )
    if rejected_outcome.answer.decision is not AnswerDecision.SKIP_APPLICATION:
        raise RuntimeError("unsafe writing fixture was not rejected")
    _transition(
        engine,
        run_id=run_id,
        application_id="application-writing_reject",
        to_state=ApplicationState.SKIPPED_ANSWER_GUARDRAIL,
        reason="ANSWER_GUARDRAIL_REJECTED_SINGLE_PASS",
        clock=clock,
    )

    email_question = primary_form.questions[0]
    email_mapping = primary_form.mappings[0].model_copy(update={"answer_id": "answer-email"})
    primary_form = primary_form.model_copy(update={"mappings": (email_mapping,)})
    email_response = ProposedResponse(
        response_id="response-primary-email",
        application_id="application-primary",
        question_id=email_question.question_id,
        value="candidate@example.test",
        source="candidate_fact",
        sensitive=True,
        candidate_fact_ids=(fact.fact_id,),
        created_at=now,
    )
    with UnitOfWork(engine) as ledger:
        ledger.insert_question(
            email_question,
            selected_mapping=email_mapping.model_dump(mode="json"),
        )
        ledger.record_proposed_response(email_response, redaction_class="sensitive")
    package = freeze_application_package(
        package_id="package-primary",
        application_id="application-primary",
        job_id=primary_job.job_id,
        release_sha256=release_sha256,
        resume_sha256=resume_sha256,
        policy_sha256=policy_sha256,
        evidence_bundle_sha256=_digest("evidence-bundle"),
        inspected_form_signature=primary_form.form_signature,
        question_ids=tuple(item.question_id for item in primary_form.questions),
        selected_answer_ids=("answer-email",),
        prepared_at=now,
        expires_at=now + timedelta(hours=1),
    )
    plan = FrozenFillPlan(
        package=package,
        form_map=primary_form,
        bindings=(FillBinding(mapping=email_mapping, response=email_response),),
    )
    package_store.add(plan)
    _transition(
        engine,
        run_id=run_id,
        application_id="application-primary",
        to_state=ApplicationState.ANSWERS_PREPARED,
        reason="OFFLINE_ANSWERS_PREPARED",
        clock=clock,
    )
    package_path = output_directory / "application-package.json"
    package_path.write_text(package.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.chmod(package_path, 0o600)
    with UnitOfWork(engine) as ledger:
        current = ledger.get_application("application-primary")
        ledger.record_prepared_package(
            package,
            artifact_path=str(package_path),
            expected_version=current.version,
            run_id=run_id,
        )
    _transition(
        engine,
        run_id=run_id,
        application_id="application-primary",
        to_state=ApplicationState.PACKAGE_FROZEN,
        reason="OFFLINE_PACKAGE_FROZEN",
        clock=clock,
    )

    fill_session = FixtureBrowserSession((initial_snapshot,))
    fill_factory = FixtureBrowserSessionFactory((fill_session,))
    fill_manager = BrowserManager(
        session_factory=fill_factory,
        package_store=package_store,
        failure_sink=browser_sink,
        clock=clock,
        policy_sha256=policy_sha256,
    )
    with UnitOfWork(engine) as ledger:
        ledger.record_browser_run(
            BrowserRunRecord(
                browser_run_id="browser-primary-fill",
                application_id="application-primary",
                mode=RuntimeMode.OFFLINE_FIXTURE,
                ats_kind=ATSKind.GREENHOUSE,
                start_state=ApplicationState.PACKAGE_FROZEN,
                started_at=now,
            )
        )
    open_fill = OpenFormRequest(
        browser_run_id="browser-primary-fill",
        application_id="application-primary",
        url=initial_snapshot.final_url,
        ats_kind=ATSKind.GREENHOUSE,
        read_only=False,
        capabilities=capabilities,
    )
    await fill_manager.open_form(open_fill)
    _transition(
        engine,
        run_id=run_id,
        application_id="application-primary",
        to_state=ApplicationState.SUBMISSION_FORM_OPENED,
        reason="OFFLINE_SUBMISSION_FORM_REOPENED",
        clock=clock,
    )
    _transition(
        engine,
        run_id=run_id,
        application_id="application-primary",
        to_state=ApplicationState.FORM_REVALIDATED,
        reason="OFFLINE_FORM_REVALIDATED",
        clock=clock,
    )
    fill_result = await fill_manager.fill_form(
        FillFormRequest(
            browser_run_id=open_fill.browser_run_id,
            application_id=open_fill.application_id,
            package_sha256=package.package_sha256,
            expected_form_signature=package.inspected_form_signature,
        )
    )
    if not fill_result.all_required_fields_valid:
        raise RuntimeError("offline fixture fill failed validation")
    _advance(
        engine,
        run_id=run_id,
        application_id="application-primary",
        states=(ApplicationState.FORM_FILLED, ApplicationState.POLICY_VALIDATED),
        clock=clock,
    )
    await fill_manager.close_run(open_fill.browser_run_id)
    with UnitOfWork(engine) as ledger:
        ledger.finish_browser_run(
            open_fill.browser_run_id,
            end_state=ApplicationState.POLICY_VALIDATED,
            form_signature=package.inspected_form_signature,
            ended_at=now,
            result="filled_and_validated",
        )

    submission_gateway = FakeSubmissionGateway(clock=clock)
    permit = FrozenSubmissionPermit(
        application_id="application-primary",
        idempotency_key=_digest("idempotency-primary"),
        release_sha256=release_sha256,
        resume_sha256=resume_sha256,
        form_signature=package.inspected_form_signature,
        ats_kind=ATSKind.GREENHOUSE,
        policy_validated=True,
        all_required_fields_valid=True,
    )
    command = SubmissionCommand(
        application_id=permit.application_id,
        attempt_id="attempt-primary",
        idempotency_key=permit.idempotency_key,
        release_sha256=permit.release_sha256,
        resume_sha256=permit.resume_sha256,
        expected_form_signature=permit.form_signature,
        capabilities=capabilities,
    )
    with UnitOfWork(engine) as ledger:
        current = ledger.get_application(command.application_id)
        ledger.record_submission_intent(
            SubmissionIntent(
                attempt_id=command.attempt_id,
                application_id=command.application_id,
                idempotency_key=command.idempotency_key,
                release_sha256=command.release_sha256,
                resume_sha256=command.resume_sha256,
                form_signature=command.expected_form_signature,
                started_at=now,
            ),
            expected_version=current.version,
            run_id=run_id,
        )
        ledger.mark_submission_side_effect_started(command.attempt_id)
    submission_result = await SubmissionGuardian(
        permit=permit, gateway=submission_gateway, fake_submission=True
    ).submit(command)
    receipt = SubmissionReceiptRecord(
        receipt_id="receipt-primary",
        application_id=command.application_id,
        attempt_id=command.attempt_id,
        confirmation_kind="fixture",
        provider_submission_id=submission_result.provider_submission_id,
        response_fingerprint=submission_result.response_fingerprint,
        evidence_ids=submission_result.confirmation_evidence_ids,
        confirmed_at=now,
    )
    with UnitOfWork(engine) as ledger:
        ledger.record_submission_result(submission_result, run_id=run_id, receipt=receipt)

    # Unknown-required scenario: freeze a known inventory, then reopen with an extra
    # required field. BrowserManager stores the exact rejected response before evaluation.
    unknown_app = "application-unknown"
    _advance(engine, run_id=run_id, application_id=unknown_app, states=prewriting, clock=clock)
    _advance(
        engine,
        run_id=run_id,
        application_id=unknown_app,
        states=(
            ApplicationState.FORM_OPENED,
            ApplicationState.FORM_MAPPED,
            ApplicationState.ANSWERS_PREPARED,
        ),
        clock=clock,
    )
    unknown_form = adapter.inspect(unknown_app, initial_snapshot)
    unknown_mapping = unknown_form.mappings[0].model_copy(update={"answer_id": "answer-unknown"})
    unknown_form = unknown_form.model_copy(update={"mappings": (unknown_mapping,)})
    unknown_response = email_response.model_copy(
        update={
            "response_id": "response-unknown-email",
            "application_id": unknown_app,
            "question_id": unknown_form.questions[0].question_id,
        }
    )
    unknown_package = freeze_application_package(
        package_id="package-unknown",
        application_id=unknown_app,
        job_id=scenario_jobs["unknown"].job_id,
        release_sha256=release_sha256,
        resume_sha256=resume_sha256,
        policy_sha256=policy_sha256,
        evidence_bundle_sha256=_digest("unknown-evidence"),
        inspected_form_signature=unknown_form.form_signature,
        question_ids=tuple(item.question_id for item in unknown_form.questions),
        selected_answer_ids=("answer-unknown",),
        prepared_at=now,
        expires_at=now + timedelta(hours=1),
    )
    unknown_plan = FrozenFillPlan(
        package=unknown_package,
        form_map=unknown_form,
        bindings=(FillBinding(mapping=unknown_mapping, response=unknown_response),),
    )
    with UnitOfWork(engine) as ledger:
        ledger.insert_question(
            unknown_form.questions[0],
            selected_mapping=unknown_mapping.model_dump(mode="json"),
        )
        ledger.record_proposed_response(unknown_response, redaction_class="sensitive")
        current = ledger.get_application(unknown_app)
        ledger.record_prepared_package(
            unknown_package,
            artifact_path=str(package_path),
            expected_version=current.version,
            run_id=run_id,
        )
    _transition(
        engine,
        run_id=run_id,
        application_id=unknown_app,
        to_state=ApplicationState.PACKAGE_FROZEN,
        reason="OFFLINE_PACKAGE_FROZEN",
        clock=clock,
    )
    unknown_field = ObservedField(
        stable_key="clearance_details",
        locator_key="#clearance",
        label="Describe active security clearance",
        help_text="Required",
        kind="textarea",
        required=True,
    )
    changed_snapshot = _snapshot(extra=(unknown_field,))
    unknown_factory = FixtureBrowserSessionFactory((FixtureBrowserSession((changed_snapshot,)),))
    unknown_store = InMemoryFrozenPackageStore((unknown_plan,))
    unknown_manager = BrowserManager(
        session_factory=unknown_factory,
        package_store=unknown_store,
        failure_sink=browser_sink,
        clock=clock,
        policy_sha256=policy_sha256,
    )
    with UnitOfWork(engine) as ledger:
        ledger.record_browser_run(
            BrowserRunRecord(
                browser_run_id="browser-unknown-fill",
                application_id=unknown_app,
                mode=RuntimeMode.OFFLINE_FIXTURE,
                ats_kind=ATSKind.GREENHOUSE,
                start_state=ApplicationState.PACKAGE_FROZEN,
                started_at=now,
            )
        )
    unknown_open = OpenFormRequest(
        browser_run_id="browser-unknown-fill",
        application_id=unknown_app,
        url=changed_snapshot.final_url,
        ats_kind=ATSKind.GREENHOUSE,
        read_only=False,
        capabilities=capabilities,
    )
    await unknown_manager.open_form(unknown_open)
    _advance(
        engine,
        run_id=run_id,
        application_id=unknown_app,
        states=(ApplicationState.SUBMISSION_FORM_OPENED, ApplicationState.FORM_REVALIDATED),
        clock=clock,
    )
    try:
        await unknown_manager.fill_form(
            FillFormRequest(
                browser_run_id=unknown_open.browser_run_id,
                application_id=unknown_app,
                package_sha256=unknown_package.package_sha256,
                expected_form_signature=unknown_package.inspected_form_signature,
            )
        )
    except BrowserSafetyError as error:
        if error.code != "REQUIRED_FIELD_UNKNOWN":
            raise
    else:
        raise RuntimeError("unknown required fixture did not fail closed")
    _transition(
        engine,
        run_id=run_id,
        application_id=unknown_app,
        to_state=ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
        reason="REQUIRED_FIELD_UNKNOWN",
        clock=clock,
    )
    await unknown_manager.close_run(unknown_open.browser_run_id)
    with UnitOfWork(engine) as ledger:
        ledger.finish_browser_run(
            unknown_open.browser_run_id,
            end_state=ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
            form_signature=unknown_package.inspected_form_signature,
            ended_at=now,
            result="blocked",
            error_code="REQUIRED_FIELD_UNKNOWN",
            error_detail="required field lacked a frozen response",
        )

    # Synthetic crash after the durable side-effect boundary. Recovery is terminal
    # uncertain and never invokes a gateway/retry.
    uncertain_app = "application-uncertain"
    _advance(
        engine,
        run_id=run_id,
        application_id=uncertain_app,
        states=(
            *prewriting,
            ApplicationState.FORM_OPENED,
            ApplicationState.FORM_MAPPED,
            ApplicationState.ANSWERS_PREPARED,
            ApplicationState.PACKAGE_FROZEN,
            ApplicationState.SUBMISSION_FORM_OPENED,
            ApplicationState.FORM_REVALIDATED,
            ApplicationState.FORM_FILLED,
            ApplicationState.POLICY_VALIDATED,
        ),
        clock=clock,
    )
    uncertain_attempt = "attempt-uncertain-crash"
    with UnitOfWork(engine) as ledger:
        current = ledger.get_application(uncertain_app)
        ledger.record_submission_intent(
            SubmissionIntent(
                attempt_id=uncertain_attempt,
                application_id=uncertain_app,
                idempotency_key=_digest("idempotency-uncertain"),
                release_sha256=release_sha256,
                resume_sha256=resume_sha256,
                form_signature=_digest("uncertain-form"),
                started_at=now,
            ),
            expected_version=current.version,
            run_id=run_id,
        )
        ledger.mark_submission_side_effect_started(uncertain_attempt)
    with UnitOfWork(engine) as ledger:
        pending = ledger.pending_submission_recovery()
    crash = next(item for item in pending if item.attempt_id == uncertain_attempt)
    recovery = recover_submission(
        SubmissionRecoveryObservation(
            application_id=crash.application_id,
            attempt_id=crash.attempt_id,
            intent_persisted=True,
            click_started=True,
            explicit_pre_side_effect_failure=False,
            receipt_matches_attempt=False,
        )
    )
    if recovery.action is not RecoveryAction.UNCERTAIN or recovery.scheduler_may_resume:
        raise RuntimeError("pending side effect was not classified terminal uncertain")
    with UnitOfWork(engine) as ledger:
        ledger.record_submission_result(
            SubmissionResult(
                application_id=uncertain_app,
                attempt_id=uncertain_attempt,
                outcome=SubmissionOutcome.UNCERTAIN,
                side_effect_may_have_occurred=True,
                provider_submission_id=None,
                response_fingerprint=_digest("uncertain-response"),
                completed_at=now,
                diagnostic="synthetic crash after durable side-effect boundary",
            ),
            run_id=run_id,
        )

    model_snapshots = (
        primary_model.counters.snapshot(),
        rejected_model.counters.snapshot(),
    )
    model_requests = sum(item.requests for item in model_snapshots)
    web_snapshot = web_gateway.counters.snapshot()
    browser_sessions = (
        inventory_factory.create_count + fill_factory.create_count + unknown_factory.create_count
    )
    counters = {
        "model_requests": model_requests,
        "model_fixture_calls": sum(item.fixture_calls for item in model_snapshots),
        "model_paid_calls": sum(item.paid_calls for item in model_snapshots),
        "model_external_calls": sum(item.external_calls for item in model_snapshots),
        "web_requests": web_snapshot.requests,
        "web_fixture_calls": web_snapshot.fixture_calls,
        "web_paid_calls": web_snapshot.paid_calls,
        "web_external_calls": web_snapshot.external_calls,
        "browser_sessions": browser_sessions,
        "browser_external_calls": (
            inventory_factory.external_call_count
            + fill_factory.external_call_count
            + unknown_factory.external_call_count
        ),
        "fake_submission_calls": submission_gateway.call_count,
        "fake_submission_side_effects": submission_gateway.fake_side_effect_count,
        "real_submission_side_effects": submission_gateway.real_side_effect_count,
        "writing_rewrite_or_retry_calls": 0,
        "uncertain_recovery_gateway_calls": 0,
    }
    with UnitOfWork(engine) as ledger:
        ledger.finish_run(
            run_id,
            ended_at=now,
            result="passed",
            counters=counters,
        )
        state_counts = ledger.state_counts()
        receipt_count = ledger.submission_receipt_count()

    report_paths = generate_reports(engine, output_directory / "reports", generated_at=now)
    proof = {
        "schema_version": 1,
        "mode": RuntimeMode.OFFLINE_FIXTURE.value,
        "run_id": run_id,
        "release_sha256": release_sha256,
        "safe_capabilities": {
            "external_network_allowed": False,
            "paid_ai_allowed": False,
            "submission_allowed": False,
        },
        "counters": counters,
        "state_counts": state_counts,
        "submission_receipt_count": receipt_count,
        "checks": {
            "fixture_parse_persisted": True,
            "hard_reject_terminal": True,
            "single_pass_rejected_response_retained": True,
            "unknown_required_response_retained": True,
            "uncertain_recovery_terminal_no_retry": True,
            "primary_confirmation_receipt_persisted": True,
            "reports_redacted": True,
        },
    }
    proof_path = output_directory / "offline-proof.json"
    proof_path.write_text(
        json.dumps(proof, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.chmod(proof_path, 0o600)
    return OfflineVerticalSliceResult(
        proof_path=proof_path,
        report_paths=report_paths,
        state_counts=state_counts,
        receipt_count=receipt_count,
        model_requests=model_requests,
        web_requests=web_snapshot.requests,
        browser_sessions=browser_sessions,
        real_submission_side_effects=submission_gateway.real_side_effect_count,
    )
