from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import sqlalchemy as sa
from sqlalchemy import Engine

from nope.contracts.candidate import CandidateFact, ProjectCard
from nope.contracts.eligibility import EligibilityDecision, EligibilityReason
from nope.contracts.enums import (
    ApplicationState,
    ATSKind,
    EligibilityOutcome,
    FitTier,
    OpportunityKind,
    ReleaseState,
    RuntimeMode,
)
from nope.contracts.evidence import EvidenceBoundValue
from nope.contracts.jobs import CanonicalJob, Company, SalaryRange
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.contracts.research import ResearchEvidence
from nope.contracts.scoring import FitComponents, FitScore
from nope.persistence.models import (
    ApplicationRecord,
    AuditEventRecord,
    BrowserRunRecord,
    JobSnapshotRecord,
    ModelCallRecord,
    RunRecord,
)
from nope.persistence.repositories import LedgerIntegrityError
from nope.persistence.schema_v1 import (
    audit_events,
    browser_runs,
    candidate_facts,
    eligibility_decisions,
    fit_scores,
    job_snapshots,
    jobs,
    model_calls,
    project_cards,
    research_evidence,
    runs,
)
from nope.persistence.uow import UnitOfWork

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 9, 30, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64


def _release() -> RunRelease:
    return RunRelease(
        release_id="release-roundtrip",
        version=1,
        state=ReleaseState.POLICY_FROZEN,
        hashes=ReleaseHashes(
            config_sha256=SHA_A,
            dossier_sha256=SHA_A,
            resume_sha256=SHA_A,
            prompts_sha256=SHA_A,
            code_contract_sha256=SHA_A,
        ),
        release_sha256=SHA_B,
        frozen_at=NOW,
    )


def _job() -> CanonicalJob:
    unknown_text = EvidenceBoundValue[str](value=None, confidence=0.0)
    unknown_decimal = EvidenceBoundValue[Decimal](value=None, confidence=0.0)
    unknown_salary = EvidenceBoundValue[SalaryRange](value=None, confidence=0.0)
    unknown_time = EvidenceBoundValue[datetime](value=None, confidence=0.0)
    return CanonicalJob(
        job_id="job-roundtrip",
        fingerprint=SHA_C,
        opportunity_kind=OpportunityKind.JOB,
        ats_kind=ATSKind.ASHBY,
        source_external_id="fixture-external",
        application_url="https://example.test/apply",
        canonical_url="https://example.test/job",
        company_id="company-roundtrip",
        company_name="Roundtrip Co",
        title="Software Engineer",
        role_family="software_engineering",
        level="entry",
        employment_type="full_time",
        locations=("India",),
        remote_policy=unknown_text,
        requested_experience_years=unknown_decimal,
        graduation_window=unknown_text,
        required_skills=("Python",),
        preferred_skills=(),
        responsibilities=("Build systems",),
        authorization_text=unknown_text,
        sponsorship=unknown_text,
        salary=unknown_salary,
        posted_at=unknown_time,
        closes_at=unknown_time,
        status=EvidenceBoundValue[str](value="open", confidence=1.0),
        parser_confidence=1.0,
        source_evidence_ids=(),
    )


def test_all_foundation_repositories_write_valid_frozen_schema_rows(
    ledger_engine: Engine,
) -> None:
    release = _release()
    with UnitOfWork(ledger_engine) as ledger:
        ledger.insert_release(release, artifact_paths=("release.json",))
        assert ledger.get_release(release.release_id) == release
        ledger.insert_run(
            RunRecord(
                run_id="run-roundtrip",
                mode=RuntimeMode.OFFLINE_FIXTURE,
                release_id=release.release_id,
                started_at=NOW,
                settings_sha256=SHA_C,
                process_id=321,
            )
        )
        fact_hash = ledger.insert_candidate_fact(
            CandidateFact(
                fact_id="fact-1",
                category="skills",
                claim="Uses Python",
                source_refs=("resume:1",),
                verified=True,
                confidence=1.0,
                allowed_uses=frozenset({"application"}),
                sensitivity="public",
            ),
            recorded_at=NOW,
        )
        card_hash = ledger.insert_project_card(
            ProjectCard(
                project_id="project-1",
                name="Fixture Project",
                one_line_summary="A deterministic fixture",
                problem="Testing persistence",
                motivation="Prevent regressions",
                architecture=("SQLite",),
                technologies=("Python",),
                individual_contribution=("Designed it",),
                hard_decisions=("Fail closed",),
                tradeoffs=("Local only",),
                failures_and_debugging=("Datetime serialization",),
                evaluation_method=("Offline tests",),
                verified_metrics=(),
                lessons=("Keep exact evidence",),
                role_relevance_tags=("backend",),
                source_refs=("fixture",),
            ),
            recorded_at=NOW,
        )
        ledger.upsert_company(
            Company(
                company_id="company-roundtrip",
                canonical_name="Roundtrip Co",
                canonical_domain="example.test",
            ),
            recorded_at=NOW,
        )
        assert ledger.insert_job(_job(), observed_at=NOW)
        snapshot = JobSnapshotRecord(
            snapshot_id="snapshot-roundtrip",
            job_id="job-roundtrip",
            source_url="https://example.test/job",
            retrieved_at=NOW,
            content_sha256=SHA_A,
            parsed_payload={"parser": "ashby", "version": 1},
            http_metadata={"etag": "fixture-etag"},
            raw_artifact_path="fixtures/job.json",
        )
        assert ledger.record_job_snapshot(snapshot)
        assert not ledger.record_job_snapshot(snapshot)
        ledger.record_eligibility_decision(
            EligibilityDecision(
                decision_id="decision-1",
                job_id="job-roundtrip",
                outcome=EligibilityOutcome.ELIGIBLE,
                reasons=(
                    EligibilityReason(
                        rule_id="fixture-rule",
                        message="Eligible fixture",
                        observed_value="open",
                        policy_value="open",
                        evidence_ids=(),
                        confidence=1.0,
                        hard=False,
                    ),
                ),
                policy_sha256=SHA_B,
                decided_at=NOW,
            )
        )
        ledger.record_research_evidence(
            ResearchEvidence(
                evidence_id="research-1",
                company_id="company-roundtrip",
                job_id="job-roundtrip",
                topic="company_product",
                claim="Roundtrip Co builds fixture systems.",
                source_url="https://example.test/about",
                source_sha256=SHA_B,
                retrieved_at=NOW,
                support_text="Fixture systems",
                confidence=1.0,
            ),
            artifact_path="fixtures/about.html",
        )
        ledger.record_fit_score(
            FitScore(
                score_id="score-1",
                job_id="job-roundtrip",
                components=FitComponents(
                    demonstrated_evidence=1.0,
                    role_family_alignment=1.0,
                    technical_overlap=1.0,
                    level_compatibility=1.0,
                    company_quality=1.0,
                    location_authorization=1.0,
                    career_goal_alignment=1.0,
                    freshness=1.0,
                ),
                total=1.0,
                tier=FitTier.A,
                rationale=("deterministic fixture",),
                candidate_fact_ids=("fact-1",),
                research_evidence_ids=("research-1",),
                scorer_version="fixture-v1",
                scored_at=NOW,
            )
        )
        ledger.create_application(
            ApplicationRecord(
                application_id="application-roundtrip",
                job_id="job-roundtrip",
                release_id=release.release_id,
                current_state=ApplicationState.FORM_OPENED,
                resume_sha256=SHA_A,
                policy_sha256=SHA_B,
                idempotency_key=SHA_C,
                created_at=NOW,
                updated_at=NOW,
                last_transition_at=NOW,
            )
        )
        ledger.record_browser_run(
            BrowserRunRecord(
                browser_run_id="browser-1",
                application_id="application-roundtrip",
                mode=RuntimeMode.OFFLINE_FIXTURE,
                ats_kind=ATSKind.ASHBY,
                start_state=ApplicationState.FORM_OPENED,
                end_state=ApplicationState.FORM_MAPPED,
                started_at=NOW,
                ended_at=NOW + timedelta(seconds=2),
                result="mapped",
            )
        )
        ledger.record_model_call(
            ModelCallRecord(
                model_call_id="model-1",
                run_id="run-roundtrip",
                application_id="application-roundtrip",
                job_id="job-roundtrip",
                provider="mock",
                deployment="fixture",
                reason="test",
                prompt_sha256=SHA_A,
                request_sha256=SHA_B,
                response_schema="Fixture",
                status="completed",
                input_tokens=10,
                output_tokens=5,
                estimated_cost_microusd=0,
                cached=False,
                started_at=NOW,
                completed_at=NOW + timedelta(seconds=1),
            )
        )
        ledger.append_audit_event(
            AuditEventRecord(
                event_id="audit-1",
                run_id="run-roundtrip",
                application_id="application-roundtrip",
                job_id="job-roundtrip",
                event_type="fixture",
                severity="info",
                actor="test",
                reason_code="FIXTURE_RECORDED",
                details={"safe": True},
                evidence_ids=(),
                occurred_at=NOW,
            )
        )
        ledger.finish_run(
            "run-roundtrip",
            ended_at=NOW + timedelta(seconds=3),
            result="passed",
            counters={"applications": 1},
        )
        assert ledger.total_model_cost_microusd(run_id="run-roundtrip") == 0

    assert len(fact_hash) == len(card_hash) == 64
    with ledger_engine.connect() as connection:
        for table in (
            candidate_facts,
            project_cards,
            jobs,
            job_snapshots,
            eligibility_decisions,
            research_evidence,
            fit_scores,
            browser_runs,
            model_calls,
            audit_events,
        ):
            assert connection.scalar(sa.select(sa.func.count()).select_from(table)) == 1
        finished_run = connection.execute(sa.select(runs)).mappings().one()
        assert finished_run["result"] == "passed"
        assert finished_run["counters"] == {"applications": 1}


def test_reobserved_identical_job_updates_last_seen_without_duplicate(
    ledger_engine: Engine,
) -> None:
    with UnitOfWork(ledger_engine) as ledger:
        ledger.upsert_company(
            Company(
                company_id="company-roundtrip",
                canonical_name="Roundtrip Co",
                canonical_domain="example.test",
            ),
            recorded_at=NOW,
        )
        assert ledger.insert_job(_job(), observed_at=NOW)
        assert not ledger.insert_job(_job(), observed_at=NOW + timedelta(hours=1))

    with ledger_engine.connect() as connection:
        rows = connection.execute(sa.select(jobs)).mappings().all()
        assert len(rows) == 1
        assert rows[0]["last_seen_at"] == (NOW + timedelta(hours=1)).replace(tzinfo=None)


def test_job_fingerprint_cannot_be_reassigned_to_another_job_id(
    ledger_engine: Engine,
) -> None:
    with pytest.raises(LedgerIntegrityError, match="identity conflicts"):
        with UnitOfWork(ledger_engine) as ledger:
            ledger.upsert_company(
                Company(
                    company_id="company-roundtrip",
                    canonical_name="Roundtrip Co",
                    canonical_domain="example.test",
                ),
                recorded_at=NOW,
            )
            ledger.insert_job(_job(), observed_at=NOW)
            ledger.insert_job(
                _job().model_copy(update={"job_id": "job-conflict"}),
                observed_at=NOW,
            )
