from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any, NoReturn
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy import Connection
from sqlalchemy.exc import IntegrityError

from nope.contracts.candidate import CandidateFact, ProjectCard
from nope.contracts.eligibility import EligibilityDecision
from nope.contracts.enums import ApplicationState, ReleaseState, SubmissionOutcome
from nope.contracts.forms import (
    ApplicationQuestion,
    FormFillAttempt,
    PreparedApplicationPackage,
)
from nope.contracts.jobs import CanonicalJob, Company
from nope.contracts.releases import (
    ReleaseGateDecision,
    ReleaseGateMeasurement,
    ReleaseHashes,
    RunRelease,
)
from nope.contracts.research import ResearchEvidence
from nope.contracts.runtime import StateTransition, SubmissionResult
from nope.contracts.scoring import FitScore
from nope.contracts.writing import GroundedAnswer, GuardrailEvaluation, ProposedResponse
from nope.persistence.models import (
    ApplicationRecord,
    AuditEventRecord,
    BrowserRunRecord,
    FailureCluster,
    JobSnapshotRecord,
    ModelCallRecord,
    RecoveryAttempt,
    RunRecord,
    SubmissionIntent,
    SubmissionReceiptRecord,
    terminal_submission_state,
)
from nope.persistence.schema_v1 import (
    application_answers,
    application_questions,
    application_responses,
    applications,
    audit_events,
    browser_runs,
    candidate_facts,
    companies,
    eligibility_decisions,
    fit_scores,
    guardrail_evaluations,
    job_snapshots,
    jobs,
    model_calls,
    project_cards,
    release_gate_measurements,
    research_evidence,
    run_releases,
    runs,
    submission_attempts,
    submission_receipts,
)


class LedgerError(RuntimeError):
    """Base class for expected operational-ledger failures."""


class RecordNotFoundError(LedgerError):
    """Raised when a requested ledger record does not exist."""


class ConcurrencyConflictError(LedgerError):
    """Raised when an optimistic version or expected state is stale."""


class LedgerIntegrityError(LedgerError):
    """Raised when idempotency or append-only constraints are violated."""


def _raise_integrity(error: IntegrityError, context: str) -> NoReturn:
    raise LedgerIntegrityError(f"{context}: {error.orig}") from error


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _sha256(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode()).hexdigest()


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _required_aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def _application_from_row(row: Mapping[str, Any]) -> ApplicationRecord:
    return ApplicationRecord(
        application_id=row["application_id"],
        job_id=row["job_id"],
        release_id=row["release_id"],
        current_state=ApplicationState(row["current_state"]),
        resume_sha256=row["resume_sha256"],
        policy_sha256=row["policy_sha256"],
        package_sha256=row["package_sha256"],
        form_signature=row["form_signature"],
        package_artifact_path=row["package_artifact_path"],
        package_expires_at=_aware(row["package_expires_at"]),
        idempotency_key=row["idempotency_key"],
        skip_failure_reason=row["skip_failure_reason"],
        version=row["version"],
        created_at=_required_aware(row["created_at"]),
        updated_at=_required_aware(row["updated_at"]),
        last_transition_at=_required_aware(row["last_transition_at"]),
    )


class SqliteLedger:
    """Transactional SQLAlchemy Core repositories over the frozen V1 schema."""

    def __init__(self, connection: Connection, *, default_run_id: str | None = None) -> None:
        self.connection = connection
        self.default_run_id = default_run_id

    # Releases and runs -------------------------------------------------
    def insert_release(
        self,
        release: RunRelease,
        *,
        artifact_paths: Sequence[str] = (),
        pilot_started_at: datetime | None = None,
        retired_at: datetime | None = None,
    ) -> None:
        values = {
            "release_id": release.release_id,
            "version": release.version,
            "state": release.state.value,
            **release.hashes.model_dump(mode="json"),
            "release_sha256": release.release_sha256,
            "artifact_paths": list(artifact_paths),
            "frozen_at": release.frozen_at,
            "pilot_started_at": pilot_started_at,
            "pilot_approved_at": release.pilot_approved_at,
            "invalidated_at": release.invalidated_at,
            "retired_at": retired_at,
        }
        try:
            self.connection.execute(sa.insert(run_releases).values(**values))
        except IntegrityError as error:
            _raise_integrity(error, "release insert failed")

    def get_release(self, release_id: str) -> RunRelease:
        row = (
            self.connection.execute(
                sa.select(run_releases).where(run_releases.c.release_id == release_id)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RecordNotFoundError(f"release not found: {release_id}")
        return RunRelease(
            release_id=row["release_id"],
            version=row["version"],
            state=ReleaseState(row["state"]),
            hashes=ReleaseHashes(
                config_sha256=row["config_sha256"],
                dossier_sha256=row["dossier_sha256"],
                resume_sha256=row["resume_sha256"],
                prompts_sha256=row["prompts_sha256"],
                code_contract_sha256=row["code_contract_sha256"],
            ),
            release_sha256=row["release_sha256"],
            frozen_at=_aware(row["frozen_at"]),
            pilot_approved_at=_aware(row["pilot_approved_at"]),
            invalidated_at=_aware(row["invalidated_at"]),
        )

    def latest_release(self) -> RunRelease | None:
        release_id = self.connection.scalar(
            sa.select(run_releases.c.release_id).order_by(run_releases.c.version.desc()).limit(1)
        )
        return None if release_id is None else self.get_release(release_id)

    def transition_release(
        self,
        release_id: str,
        *,
        from_state: ReleaseState,
        to_state: ReleaseState,
        occurred_at: datetime,
    ) -> None:
        """Persist a runtime-approved release edge with state-based compare-and-swap."""

        timestamp_columns = {
            ReleaseState.POLICY_FROZEN: "frozen_at",
            ReleaseState.PILOT_IN_PROGRESS: "pilot_started_at",
            ReleaseState.PILOT_APPROVED: "pilot_approved_at",
            ReleaseState.INVALIDATED: "invalidated_at",
            ReleaseState.RETIRED: "retired_at",
        }
        values: dict[str, Any] = {"state": to_state.value}
        timestamp_column = timestamp_columns.get(to_state)
        if timestamp_column is not None:
            values[timestamp_column] = occurred_at
        result = self.connection.execute(
            sa.update(run_releases)
            .where(
                run_releases.c.release_id == release_id,
                run_releases.c.state == from_state.value,
            )
            .values(**values)
        )
        if result.rowcount != 1:
            if (
                self.connection.scalar(
                    sa.select(run_releases.c.release_id).where(
                        run_releases.c.release_id == release_id
                    )
                )
                is None
            ):
                raise RecordNotFoundError(f"release not found: {release_id}")
            raise ConcurrencyConflictError(f"release state changed concurrently: {release_id}")

    def record_release_gate(
        self,
        measurement: ReleaseGateMeasurement,
        decision: ReleaseGateDecision,
    ) -> None:
        if (
            measurement.measurement_id != decision.measurement_id
            or measurement.release_id != decision.release_id
            or measurement.gate is not decision.gate
            or measurement.evaluator_version != decision.evaluator_version
        ):
            raise LedgerIntegrityError("release-gate measurement and decision do not match")
        values = measurement.model_dump(mode="json")
        values["gate"] = measurement.gate.value
        values["recorded_at"] = measurement.recorded_at
        values["passed"] = decision.passed
        values["reason_codes"] = list(decision.reason_codes)
        try:
            self.connection.execute(sa.insert(release_gate_measurements).values(**values))
        except IntegrityError as error:
            _raise_integrity(error, "release-gate measurement insert failed")

    def release_gate_history(self, release_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            sa.select(release_gate_measurements)
            .where(release_gate_measurements.c.release_id == release_id)
            .order_by(
                release_gate_measurements.c.recorded_at,
                release_gate_measurements.c.measurement_id,
            )
        ).mappings()
        return [dict(row) for row in rows]

    def insert_run(self, run: RunRecord) -> None:
        values = asdict(run)
        values["mode"] = run.mode.value
        self.connection.execute(sa.insert(runs).values(**values))

    def finish_run(
        self,
        run_id: str,
        *,
        ended_at: datetime,
        result: str,
        counters: Mapping[str, Any],
        diagnostic: str | None = None,
    ) -> None:
        updated = self.connection.execute(
            sa.update(runs)
            .where(runs.c.run_id == run_id, runs.c.ended_at.is_(None))
            .values(
                ended_at=ended_at,
                result=result,
                counters=dict(counters),
                diagnostic=diagnostic,
            )
        )
        if updated.rowcount != 1:
            raise ConcurrencyConflictError(f"run is missing or already finished: {run_id}")

    # Candidate, jobs, and decisions -----------------------------------
    def insert_candidate_fact(self, fact: CandidateFact, *, recorded_at: datetime) -> str:
        payload = fact.model_dump(mode="json")
        payload["allowed_uses"] = sorted(fact.allowed_uses)
        fact_hash = _sha256(payload)
        try:
            self.connection.execute(
                sa.insert(candidate_facts).values(
                    **payload,
                    fact_sha256=fact_hash,
                    created_at=recorded_at,
                    updated_at=recorded_at,
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "candidate fact insert failed")
        return fact_hash

    def insert_project_card(self, card: ProjectCard, *, recorded_at: datetime) -> str:
        payload = card.model_dump(mode="json")
        card_hash = _sha256(payload)
        try:
            self.connection.execute(
                sa.insert(project_cards).values(
                    project_id=card.project_id,
                    name=card.name,
                    one_line_summary=card.one_line_summary,
                    problem=card.problem,
                    motivation=card.motivation,
                    card_payload=payload,
                    card_sha256=card_hash,
                    created_at=recorded_at,
                    updated_at=recorded_at,
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "project card insert failed")
        return card_hash

    def upsert_company(
        self,
        company: Company,
        *,
        recorded_at: datetime,
        metadata_json: Mapping[str, Any] | None = None,
    ) -> None:
        existing = self.connection.scalar(
            sa.select(companies.c.company_id).where(companies.c.company_id == company.company_id)
        )
        values = {
            "canonical_name": company.canonical_name,
            "normalized_name": " ".join(company.canonical_name.casefold().split()),
            "canonical_domain": company.canonical_domain,
            "metadata_json": {"aliases": list(company.aliases), **(metadata_json or {})},
            "updated_at": recorded_at,
        }
        if existing is None:
            self.connection.execute(
                sa.insert(companies).values(
                    company_id=company.company_id,
                    created_at=recorded_at,
                    **values,
                )
            )
        else:
            self.connection.execute(
                sa.update(companies)
                .where(companies.c.company_id == company.company_id)
                .values(**values)
            )

    def insert_job(self, job: CanonicalJob, *, observed_at: datetime) -> bool:
        existing_rows = (
            self.connection.execute(
                sa.select(jobs.c.job_id, jobs.c.fingerprint).where(
                    sa.or_(
                        jobs.c.job_id == job.job_id,
                        jobs.c.fingerprint == job.fingerprint,
                    )
                )
            )
            .mappings()
            .all()
        )
        if existing_rows:
            if (
                len(existing_rows) != 1
                or existing_rows[0]["job_id"] != job.job_id
                or existing_rows[0]["fingerprint"] != job.fingerprint
            ):
                raise LedgerIntegrityError("job identity conflicts with a persisted fingerprint")
            self.connection.execute(
                sa.update(jobs)
                .where(jobs.c.job_id == job.job_id)
                .values(
                    canonical_url=job.canonical_url,
                    application_url=job.application_url,
                    title=job.title,
                    role_family=job.role_family,
                    level=job.level,
                    employment_type=job.employment_type,
                    canonical_payload=job.model_dump(mode="json"),
                    parser_confidence=job.parser_confidence,
                    last_seen_at=observed_at,
                )
            )
            return False
        try:
            self.connection.execute(
                sa.insert(jobs).values(
                    job_id=job.job_id,
                    company_id=job.company_id,
                    fingerprint=job.fingerprint,
                    opportunity_kind=job.opportunity_kind.value,
                    ats_kind=job.ats_kind.value,
                    source_external_id=job.source_external_id,
                    canonical_url=job.canonical_url,
                    application_url=job.application_url,
                    title=job.title,
                    role_family=job.role_family,
                    level=job.level,
                    employment_type=job.employment_type,
                    canonical_payload=job.model_dump(mode="json"),
                    parser_confidence=job.parser_confidence,
                    first_seen_at=observed_at,
                    last_seen_at=observed_at,
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "job insert failed")
        return True

    def record_job_snapshot(self, snapshot: JobSnapshotRecord) -> bool:
        existing_rows = (
            self.connection.execute(
                sa.select(
                    job_snapshots.c.snapshot_id,
                    job_snapshots.c.job_id,
                    job_snapshots.c.content_sha256,
                ).where(
                    sa.or_(
                        job_snapshots.c.snapshot_id == snapshot.snapshot_id,
                        sa.and_(
                            job_snapshots.c.job_id == snapshot.job_id,
                            job_snapshots.c.content_sha256 == snapshot.content_sha256,
                        ),
                    )
                )
            )
            .mappings()
            .all()
        )
        if existing_rows:
            if len(existing_rows) != 1 or dict(existing_rows[0]) != {
                "snapshot_id": snapshot.snapshot_id,
                "job_id": snapshot.job_id,
                "content_sha256": snapshot.content_sha256,
            }:
                raise LedgerIntegrityError("job snapshot identity conflicts with persisted content")
            return False
        try:
            self.connection.execute(sa.insert(job_snapshots).values(**asdict(snapshot)))
        except IntegrityError as error:
            _raise_integrity(error, "job snapshot insert failed")
        return True

    def record_eligibility_decision(self, decision: EligibilityDecision) -> None:
        try:
            self.connection.execute(
                sa.insert(eligibility_decisions).values(
                    decision_id=decision.decision_id,
                    job_id=decision.job_id,
                    outcome=decision.outcome.value,
                    reasons=[reason.model_dump(mode="json") for reason in decision.reasons],
                    policy_sha256=decision.policy_sha256,
                    decided_at=decision.decided_at,
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "eligibility decision insert failed")

    def record_research_evidence(
        self,
        evidence: ResearchEvidence,
        *,
        artifact_path: str | None = None,
    ) -> None:
        try:
            self.connection.execute(
                sa.insert(research_evidence).values(
                    **evidence.model_dump(mode="python"),
                    artifact_path=artifact_path,
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "research evidence insert failed")

    def record_fit_score(self, score: FitScore) -> None:
        payload = score.model_dump(mode="python")
        payload["tier"] = score.tier.value
        try:
            self.connection.execute(sa.insert(fit_scores).values(**payload))
        except IntegrityError as error:
            _raise_integrity(error, "fit score insert failed")

    # Application and response ledger ----------------------------------
    def create_application(self, record: ApplicationRecord) -> bool:
        existing = (
            self.connection.execute(
                sa.select(applications.c.application_id, applications.c.idempotency_key).where(
                    sa.or_(
                        applications.c.application_id == record.application_id,
                        applications.c.idempotency_key == record.idempotency_key,
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            if (
                existing["application_id"] == record.application_id
                and existing["idempotency_key"] == record.idempotency_key
            ):
                return False
            raise LedgerIntegrityError("application idempotency key conflicts with another record")
        try:
            self.connection.execute(
                sa.insert(applications).values(
                    **{
                        **asdict(record),
                        "current_state": record.current_state.value,
                    },
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "application insert failed")
        return True

    def get_application(self, application_id: str) -> ApplicationRecord:
        row = (
            self.connection.execute(
                sa.select(applications).where(applications.c.application_id == application_id)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RecordNotFoundError(f"application not found: {application_id}")
        return _application_from_row(dict(row))

    def current_state(self, application_id: str) -> ApplicationState:
        return self.get_application(application_id).current_state

    def transition_application(
        self,
        transition: StateTransition,
        *,
        expected_version: int,
        run_id: str,
        actor: str = "runtime",
    ) -> int:
        result = self.connection.execute(
            sa.update(applications)
            .where(
                applications.c.application_id == transition.application_id,
                applications.c.current_state == transition.from_state.value,
                applications.c.version == expected_version,
            )
            .values(
                current_state=transition.to_state.value,
                version=applications.c.version + 1,
                updated_at=transition.occurred_at,
                last_transition_at=transition.occurred_at,
                skip_failure_reason=(
                    transition.reason_code
                    if transition.to_state.value.startswith(("skipped_", "submission_"))
                    else None
                ),
            )
        )
        if result.rowcount != 1:
            if (
                self.connection.scalar(
                    sa.select(applications.c.application_id).where(
                        applications.c.application_id == transition.application_id
                    )
                )
                is None
            ):
                raise RecordNotFoundError(f"application not found: {transition.application_id}")
            raise ConcurrencyConflictError(
                f"stale application version/state for {transition.application_id}"
            )
        self.append_audit_event(
            AuditEventRecord(
                event_id=f"transition-{uuid4()}",
                run_id=run_id,
                application_id=transition.application_id,
                event_type="application_state_transition",
                severity="info",
                actor=actor,
                prior_state=transition.from_state,
                new_state=transition.to_state,
                reason_code=transition.reason_code,
                details={"expected_version": expected_version},
                evidence_ids=transition.evidence_ids,
                occurred_at=transition.occurred_at,
            )
        )
        return expected_version + 1

    def append_transition(self, transition: StateTransition) -> None:
        if self.default_run_id is None:
            raise LedgerIntegrityError("append_transition requires a UnitOfWork run_id")
        application = self.get_application(transition.application_id)
        self.transition_application(
            transition,
            expected_version=application.version,
            run_id=self.default_run_id,
        )

    def insert_question(
        self,
        question: ApplicationQuestion,
        *,
        selected_mapping: Mapping[str, Any] | None = None,
    ) -> None:
        values = question.model_dump(mode="json")
        values["selected_mapping"] = dict(selected_mapping) if selected_mapping else None
        try:
            self.connection.execute(sa.insert(application_questions).values(**values))
        except IntegrityError as error:
            _raise_integrity(error, "application question insert failed")

    def ensure_question(self, question: ApplicationQuestion) -> None:
        """Insert a question once, rejecting an ID collision with different content."""

        row = (
            self.connection.execute(
                sa.select(application_questions).where(
                    application_questions.c.question_id == question.question_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            self.insert_question(question)
            return
        expected = question.model_dump(mode="json")
        observed = {key: row[key] for key in expected}
        if _canonical_json(observed) != _canonical_json(expected):
            raise LedgerIntegrityError("question ID collision with different observed content")

    def record_proposed_response(
        self,
        response: ProposedResponse,
        *,
        redaction_class: str,
    ) -> None:
        try:
            self.connection.execute(
                sa.insert(application_responses).values(
                    response_id=response.response_id,
                    application_id=response.application_id,
                    question_id=response.question_id,
                    value=response.value,
                    source_kind=response.source,
                    sensitive=response.sensitive,
                    redaction_class=redaction_class,
                    candidate_fact_ids=list(response.candidate_fact_ids),
                    evidence_ids=list(response.evidence_ids),
                    prompt_sha256=response.prompt_sha256,
                    model_call_id=response.model_call_id,
                    created_at=response.created_at,
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "proposed response insert failed")

    def ensure_proposed_response(
        self,
        response: ProposedResponse,
        *,
        redaction_class: str,
    ) -> None:
        """Insert an exact response once without masking a conflicting replay."""

        row = (
            self.connection.execute(
                sa.select(application_responses).where(
                    application_responses.c.response_id == response.response_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            self.record_proposed_response(response, redaction_class=redaction_class)
            return
        expected: dict[str, Any] = {
            "response_id": response.response_id,
            "application_id": response.application_id,
            "question_id": response.question_id,
            "value": response.value,
            "source_kind": response.source,
            "sensitive": response.sensitive,
            "redaction_class": redaction_class,
            "candidate_fact_ids": list(response.candidate_fact_ids),
            "evidence_ids": list(response.evidence_ids),
            "prompt_sha256": response.prompt_sha256,
            "model_call_id": response.model_call_id,
        }
        observed = {key: row[key] for key in expected}
        if _canonical_json(observed) != _canonical_json(expected):
            raise LedgerIntegrityError("response ID collision with different exact content")
        if _required_aware(row["created_at"]) != response.created_at:
            raise LedgerIntegrityError("response ID collision with different creation time")

    def proposed_response_value(self, response_id: str) -> Any:
        row = self.connection.execute(
            sa.select(application_responses.c.value).where(
                application_responses.c.response_id == response_id
            )
        ).one_or_none()
        if row is None:
            raise RecordNotFoundError(f"response not found: {response_id}")
        return row[0]

    def record_grounded_answer(
        self,
        answer: GroundedAnswer,
        *,
        application_id: str,
        evaluator_version: str,
        created_at: datetime,
    ) -> None:
        response = (
            self.connection.execute(
                sa.select(
                    application_responses.c.application_id,
                    application_responses.c.question_id,
                    application_responses.c.value,
                ).where(application_responses.c.response_id == answer.response_id)
            )
            .mappings()
            .one_or_none()
        )
        if response is None:
            raise LedgerIntegrityError("grounded answer requires a persisted proposed response")
        if (
            response["application_id"] != application_id
            or response["question_id"] != answer.question_id
            or response["value"] != answer.answer
        ):
            raise LedgerIntegrityError(
                "grounded answer must preserve the exact proposed response and ownership"
            )
        try:
            self.connection.execute(
                sa.insert(application_answers).values(
                    answer_id=answer.answer_id,
                    response_id=answer.response_id,
                    application_id=application_id,
                    question_id=answer.question_id,
                    intent=answer.intent,
                    claims=[claim.model_dump(mode="json") for claim in answer.claims],
                    unsupported_claims=list(answer.unsupported_claims),
                    sensitive_claims=list(answer.sensitive_claims),
                    voice_score=answer.voice_score,
                    relevance_score=answer.relevance_score,
                    truth_score=answer.truth_score,
                    confidence=answer.confidence,
                    decision=answer.decision.value,
                    evaluator_version=evaluator_version,
                    created_at=created_at,
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "grounded answer insert failed")

    def record_guardrail_evaluation(self, evaluation: GuardrailEvaluation) -> None:
        if evaluation.subject_kind == "response":
            owner = self.connection.scalar(
                sa.select(application_responses.c.application_id).where(
                    application_responses.c.response_id == evaluation.subject_id
                )
            )
            if owner != evaluation.application_id:
                raise LedgerIntegrityError(
                    "response guardrail must reference a persisted response for the application"
                )
        payload = evaluation.model_dump(mode="json")
        payload["guardrail_class"] = evaluation.guardrail_class.value
        payload["reason_code"] = evaluation.reason_code.value
        payload["evaluated_at"] = evaluation.evaluated_at
        try:
            self.connection.execute(sa.insert(guardrail_evaluations).values(**payload))
        except IntegrityError as error:
            _raise_integrity(error, "guardrail evaluation insert failed")

    def ensure_guardrail_evaluation(self, evaluation: GuardrailEvaluation) -> None:
        """Persist an immutable evaluation idempotently when its content is identical."""

        row = (
            self.connection.execute(
                sa.select(guardrail_evaluations).where(
                    guardrail_evaluations.c.evaluation_id == evaluation.evaluation_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            self.record_guardrail_evaluation(evaluation)
            return
        expected = evaluation.model_dump(mode="json", exclude={"evaluated_at"})
        expected["guardrail_class"] = evaluation.guardrail_class.value
        expected["reason_code"] = evaluation.reason_code.value
        observed = {key: row[key] for key in expected}
        if _canonical_json(observed) != _canonical_json(expected):
            raise LedgerIntegrityError("guardrail evaluation ID collision with different content")
        if _required_aware(row["evaluated_at"]) != evaluation.evaluated_at:
            raise LedgerIntegrityError(
                "guardrail evaluation ID collision with different evaluation time"
            )

    def record_prepared_package(
        self,
        package: PreparedApplicationPackage,
        *,
        artifact_path: str,
        expected_version: int,
        run_id: str,
    ) -> int:
        """Attach a package before runtime accepts its separately verified state edge."""

        row = (
            self.connection.execute(
                sa.select(
                    applications.c.application_id,
                    applications.c.job_id,
                    applications.c.current_state,
                    applications.c.resume_sha256,
                    applications.c.policy_sha256,
                    applications.c.version,
                    run_releases.c.release_sha256,
                )
                .join(
                    run_releases,
                    run_releases.c.release_id == applications.c.release_id,
                )
                .where(applications.c.application_id == package.application_id)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RecordNotFoundError(
                f"application not found for package: {package.application_id}"
            )
        if (
            row["job_id"] != package.job_id
            or row["resume_sha256"] != package.resume_sha256
            or row["policy_sha256"] != package.policy_sha256
            or row["release_sha256"] != package.release_sha256
        ):
            raise LedgerIntegrityError(
                "prepared package identity or frozen hashes differ from the application"
            )
        if (
            row["current_state"] != ApplicationState.ANSWERS_PREPARED.value
            or row["version"] != expected_version
        ):
            raise ConcurrencyConflictError(
                "prepared package requires the expected ANSWERS_PREPARED version"
            )
        result = self.connection.execute(
            sa.update(applications)
            .where(
                applications.c.application_id == package.application_id,
                applications.c.current_state == ApplicationState.ANSWERS_PREPARED.value,
                applications.c.version == expected_version,
            )
            .values(
                package_sha256=package.package_sha256,
                form_signature=package.inspected_form_signature,
                package_artifact_path=artifact_path,
                package_expires_at=package.expires_at,
                version=applications.c.version + 1,
                updated_at=package.prepared_at,
            )
        )
        if result.rowcount != 1:
            raise ConcurrencyConflictError("application changed while attaching package")
        self.append_audit_event(
            AuditEventRecord(
                event_id=f"package-{uuid4()}",
                run_id=run_id,
                application_id=package.application_id,
                job_id=package.job_id,
                event_type="prepared_package_attached",
                severity="info",
                actor="runtime",
                reason_code="PACKAGE_HASH_RECORDED",
                details={
                    "package_id": package.package_id,
                    "package_sha256": package.package_sha256,
                    "form_signature": package.inspected_form_signature,
                    "expected_version": expected_version,
                },
                evidence_ids=(),
                occurred_at=package.prepared_at,
            )
        )
        return expected_version + 1

    # Browser, model-cost, and audit records ----------------------------
    def record_browser_run(self, record: BrowserRunRecord) -> None:
        values = asdict(record)
        values.update(
            mode=record.mode.value,
            ats_kind=record.ats_kind.value,
            start_state=record.start_state.value,
            end_state=record.end_state.value if record.end_state else None,
        )
        try:
            self.connection.execute(sa.insert(browser_runs).values(**values))
        except IntegrityError as error:
            _raise_integrity(error, "browser run insert failed")

    def append_browser_fill_attempt(self, attempt: FormFillAttempt) -> None:
        row = (
            self.connection.execute(
                sa.select(
                    browser_runs.c.application_id,
                    browser_runs.c.field_attempts,
                ).where(browser_runs.c.browser_run_id == attempt.browser_run_id)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RecordNotFoundError(
                f"browser run not found for fill attempt: {attempt.browser_run_id}"
            )
        if row["application_id"] != attempt.application_id:
            raise LedgerIntegrityError("fill attempt belongs to a different application")
        serialized = attempt.model_dump(mode="json")
        attempts = list(row["field_attempts"] or [])
        existing = next(
            (item for item in attempts if item.get("fill_attempt_id") == attempt.fill_attempt_id),
            None,
        )
        if existing is not None:
            if _canonical_json(existing) != _canonical_json(serialized):
                raise LedgerIntegrityError("fill attempt ID collision with different exact content")
            return
        attempts.append(serialized)
        self.connection.execute(
            sa.update(browser_runs)
            .where(browser_runs.c.browser_run_id == attempt.browser_run_id)
            .values(field_attempts=attempts)
        )

    def finish_browser_run(
        self,
        browser_run_id: str,
        *,
        end_state: ApplicationState,
        form_signature: str | None,
        ended_at: datetime,
        result: str,
        error_code: str | None = None,
        error_detail: str | None = None,
        artifact_paths: Sequence[str] = (),
    ) -> None:
        updated = self.connection.execute(
            sa.update(browser_runs)
            .where(
                browser_runs.c.browser_run_id == browser_run_id,
                browser_runs.c.ended_at.is_(None),
            )
            .values(
                end_state=end_state.value,
                form_signature=form_signature,
                ended_at=ended_at,
                result=result,
                error_code=error_code,
                error_detail=error_detail,
                artifact_paths=list(artifact_paths),
            )
        )
        if updated.rowcount != 1:
            raise ConcurrencyConflictError(
                f"browser run is missing or already finished: {browser_run_id}"
            )

    def record_model_call(self, record: ModelCallRecord) -> None:
        if min(record.input_tokens, record.output_tokens, record.estimated_cost_microusd) < 0:
            raise LedgerIntegrityError("model token and cost values cannot be negative")
        try:
            self.connection.execute(sa.insert(model_calls).values(**asdict(record)))
        except IntegrityError as error:
            _raise_integrity(error, "model call insert failed")

    def total_model_cost_microusd(self, *, run_id: str | None = None) -> int:
        statement = sa.select(
            sa.func.coalesce(sa.func.sum(model_calls.c.estimated_cost_microusd), 0)
        )
        if run_id is not None:
            statement = statement.where(model_calls.c.run_id == run_id)
        return int(self.connection.scalar(statement) or 0)

    def append_audit_event(self, event: AuditEventRecord) -> None:
        values = asdict(event)
        values.update(
            prior_state=event.prior_state.value if event.prior_state else None,
            new_state=event.new_state.value if event.new_state else None,
            evidence_ids=list(event.evidence_ids),
        )
        try:
            self.connection.execute(sa.insert(audit_events).values(**values))
        except IntegrityError as error:
            _raise_integrity(error, "audit event append failed")

    # Submission intent, receipt, and recovery -------------------------
    def record_submission_intent(
        self,
        intent: SubmissionIntent,
        *,
        expected_version: int,
        run_id: str,
    ) -> bool:
        existing = (
            self.connection.execute(
                sa.select(submission_attempts).where(
                    sa.or_(
                        submission_attempts.c.attempt_id == intent.attempt_id,
                        submission_attempts.c.idempotency_key == intent.idempotency_key,
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            if (
                existing["attempt_id"] == intent.attempt_id
                and existing["application_id"] == intent.application_id
                and existing["idempotency_key"] == intent.idempotency_key
            ):
                return False
            raise LedgerIntegrityError("submission idempotency key conflicts with another attempt")

        try:
            self.connection.execute(
                sa.insert(submission_attempts).values(
                    **{
                        **asdict(intent),
                        "completed_at": None,
                        "outcome": None,
                        "side_effect_may_have_occurred": False,
                        "diagnostic": None,
                    }
                )
            )
        except IntegrityError as error:
            _raise_integrity(error, "submission intent insert failed")

        transition = StateTransition(
            application_id=intent.application_id,
            from_state=ApplicationState.POLICY_VALIDATED,
            to_state=ApplicationState.SUBMITTING,
            reason_code="SUBMISSION_INTENT_RECORDED",
            occurred_at=intent.started_at,
        )
        self.transition_application(
            transition,
            expected_version=expected_version,
            run_id=run_id,
            actor="submission_gateway",
        )
        return True

    def mark_submission_side_effect_started(self, attempt_id: str) -> bool:
        """Durably mark the final-side-effect boundary before invoking the gateway."""

        result = self.connection.execute(
            sa.update(submission_attempts)
            .where(
                submission_attempts.c.attempt_id == attempt_id,
                submission_attempts.c.completed_at.is_(None),
                submission_attempts.c.side_effect_may_have_occurred.is_(False),
            )
            .values(side_effect_may_have_occurred=True)
        )
        if result.rowcount == 1:
            return True
        existing = self.connection.execute(
            sa.select(
                submission_attempts.c.completed_at,
                submission_attempts.c.side_effect_may_have_occurred,
            ).where(submission_attempts.c.attempt_id == attempt_id)
        ).one_or_none()
        if existing is None:
            raise RecordNotFoundError(f"submission attempt not found: {attempt_id}")
        if existing.completed_at is not None:
            raise ConcurrencyConflictError(f"submission attempt is complete: {attempt_id}")
        return False

    def record_submission_checkpoint(
        self,
        result: SubmissionResult,
        *,
        run_id: str,
    ) -> bool:
        """Persist a non-terminal email-verification result without completing the attempt."""

        if result.outcome is not SubmissionOutcome.EMAIL_VERIFICATION_REQUIRED:
            raise LedgerIntegrityError(
                "only email-verification-required results may be checkpointed"
            )
        attempt = (
            self.connection.execute(
                sa.select(submission_attempts).where(
                    submission_attempts.c.attempt_id == result.attempt_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if attempt is None:
            raise RecordNotFoundError(f"submission attempt not found: {result.attempt_id}")
        if attempt["application_id"] != result.application_id:
            raise LedgerIntegrityError("submission checkpoint application does not match intent")
        if attempt["completed_at"] is not None:
            raise ConcurrencyConflictError(f"submission attempt is complete: {result.attempt_id}")
        if not attempt["side_effect_may_have_occurred"]:
            raise LedgerIntegrityError(
                "side-effect boundary must be committed before verification checkpoint"
            )
        unchanged = (
            attempt["outcome"] == result.outcome.value
            and attempt["diagnostic"] == result.diagnostic
        )
        if unchanged:
            return False
        self.connection.execute(
            sa.update(submission_attempts)
            .where(
                submission_attempts.c.attempt_id == result.attempt_id,
                submission_attempts.c.completed_at.is_(None),
            )
            .values(
                outcome=result.outcome.value,
                side_effect_may_have_occurred=True,
                diagnostic=result.diagnostic,
            )
        )
        self.append_audit_event(
            AuditEventRecord(
                event_id=f"submission-checkpoint-{uuid4()}",
                run_id=run_id,
                application_id=result.application_id,
                event_type="submission_checkpoint",
                severity="info",
                actor="submission_gateway",
                reason_code="EMAIL_VERIFICATION_REQUIRED",
                details={
                    "attempt_id": result.attempt_id,
                    "side_effect_may_have_occurred": True,
                },
                evidence_ids=(),
                occurred_at=result.completed_at,
            )
        )
        return True

    def record_submission_result(
        self,
        result: SubmissionResult,
        *,
        run_id: str,
        receipt: SubmissionReceiptRecord | None = None,
    ) -> bool:
        attempt = (
            self.connection.execute(
                sa.select(submission_attempts).where(
                    submission_attempts.c.attempt_id == result.attempt_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if attempt is None:
            raise RecordNotFoundError(f"submission attempt not found: {result.attempt_id}")
        if attempt["application_id"] != result.application_id:
            raise LedgerIntegrityError("submission result application does not match intent")
        if attempt["completed_at"] is not None:
            if attempt["outcome"] == result.outcome.value:
                return False
            raise LedgerIntegrityError("completed submission result cannot change outcome")
        if result.outcome is SubmissionOutcome.CONFIRMED:
            if receipt is None:
                raise LedgerIntegrityError("confirmed submission requires a receipt")
            if (
                receipt.application_id != result.application_id
                or receipt.attempt_id != result.attempt_id
            ):
                raise LedgerIntegrityError("receipt does not match submission result")
        elif receipt is not None:
            raise LedgerIntegrityError("only a confirmed submission may create a receipt")

        stored_side_effect = bool(attempt["side_effect_may_have_occurred"])
        if result.side_effect_may_have_occurred and not stored_side_effect:
            raise LedgerIntegrityError(
                "side-effect boundary must be committed before recording this result"
            )
        if stored_side_effect and not result.side_effect_may_have_occurred:
            raise LedgerIntegrityError(
                "submission result cannot downgrade a committed side-effect boundary"
            )
        self.connection.execute(
            sa.update(submission_attempts)
            .where(submission_attempts.c.attempt_id == result.attempt_id)
            .values(
                completed_at=result.completed_at,
                outcome=result.outcome.value,
                side_effect_may_have_occurred=result.side_effect_may_have_occurred,
                diagnostic=result.diagnostic,
            )
        )

        application = self.get_application(result.application_id)
        if application.current_state is not ApplicationState.SUBMITTING:
            raise ConcurrencyConflictError("submission result requires SUBMITTING state")
        terminal_state = terminal_submission_state(result.outcome)
        if receipt is not None:
            try:
                receipt_values = asdict(receipt)
                receipt_values["evidence_ids"] = list(receipt.evidence_ids)
                self.connection.execute(sa.insert(submission_receipts).values(**receipt_values))
            except IntegrityError as error:
                _raise_integrity(error, "submission receipt insert failed")

        transition_states = (
            (
                (ApplicationState.SUBMITTING, ApplicationState.SUBMITTED),
                (ApplicationState.SUBMITTED, ApplicationState.CONFIRMATION_CAPTURED),
            )
            if result.outcome is SubmissionOutcome.CONFIRMED
            else ((ApplicationState.SUBMITTING, terminal_state),)
        )
        current_version = application.version
        for prior_state, new_state in transition_states:
            state_update = self.connection.execute(
                sa.update(applications)
                .where(
                    applications.c.application_id == result.application_id,
                    applications.c.version == current_version,
                    applications.c.current_state == prior_state.value,
                )
                .values(
                    current_state=new_state.value,
                    version=applications.c.version + 1,
                    updated_at=result.completed_at,
                    last_transition_at=result.completed_at,
                    skip_failure_reason=(
                        None
                        if result.outcome is SubmissionOutcome.CONFIRMED
                        else f"SUBMISSION_{result.outcome.value.upper()}"
                    ),
                )
            )
            if state_update.rowcount != 1:
                raise ConcurrencyConflictError("submission state changed concurrently")
            self.append_audit_event(
                AuditEventRecord(
                    event_id=f"submission-{uuid4()}",
                    run_id=run_id,
                    application_id=result.application_id,
                    event_type="submission_result",
                    severity=("error" if result.outcome is SubmissionOutcome.UNCERTAIN else "info"),
                    actor="submission_gateway",
                    prior_state=prior_state,
                    new_state=new_state,
                    reason_code=(
                        "SUBMISSION_CONFIRMED"
                        if new_state is ApplicationState.SUBMITTED
                        else "CONFIRMATION_CAPTURED"
                        if new_state is ApplicationState.CONFIRMATION_CAPTURED
                        else f"SUBMISSION_{result.outcome.value.upper()}"
                    ),
                    details={
                        "attempt_id": result.attempt_id,
                        "side_effect_may_have_occurred": (result.side_effect_may_have_occurred),
                    },
                    evidence_ids=result.confirmation_evidence_ids,
                    occurred_at=result.completed_at,
                )
            )
            current_version += 1
        return True

    def has_submission_receipt(self, application_id: str) -> bool:
        return (
            self.connection.scalar(
                sa.select(sa.func.count())
                .select_from(submission_receipts)
                .where(submission_receipts.c.application_id == application_id)
            )
            or 0
        ) > 0

    def submission_receipt_count(self) -> int:
        return int(
            self.connection.scalar(sa.select(sa.func.count()).select_from(submission_receipts)) or 0
        )

    def has_uncertain_submission(self, application_id: str) -> bool:
        return self.current_state(application_id) is ApplicationState.SUBMISSION_UNCERTAIN

    def pending_submission_recovery(self) -> tuple[RecoveryAttempt, ...]:
        rows = self.connection.execute(
            sa.select(
                submission_attempts.c.attempt_id,
                submission_attempts.c.application_id,
                submission_attempts.c.started_at,
                submission_attempts.c.side_effect_may_have_occurred,
            )
            .join(
                applications,
                applications.c.application_id == submission_attempts.c.application_id,
            )
            .where(
                submission_attempts.c.completed_at.is_(None),
                applications.c.current_state == ApplicationState.SUBMITTING.value,
            )
            .order_by(submission_attempts.c.started_at, submission_attempts.c.attempt_id)
        ).mappings()
        return tuple(
            RecoveryAttempt(
                attempt_id=row["attempt_id"],
                application_id=row["application_id"],
                started_at=_required_aware(row["started_at"]),
                side_effect_may_have_occurred=bool(row["side_effect_may_have_occurred"]),
                classification=(
                    "uncertain_side_effect"
                    if row["side_effect_may_have_occurred"]
                    else "safe_before_side_effect"
                ),
            )
            for row in rows
        )

    # Reporting queries -------------------------------------------------
    def failure_clusters(self, *, example_limit: int = 3) -> tuple[FailureCluster, ...]:
        failed = self.connection.execute(
            sa.select(guardrail_evaluations)
            .where(guardrail_evaluations.c.passed.is_(False))
            .order_by(
                guardrail_evaluations.c.reason_code,
                guardrail_evaluations.c.guardrail_id,
                guardrail_evaluations.c.evaluation_id,
            )
        ).mappings()
        grouped: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
        for row in failed:
            key = (
                row["guardrail_id"],
                row["guardrail_class"],
                row["reason_code"],
                row["stage"],
            )
            grouped.setdefault(key, []).append(dict(row))

        clusters: list[FailureCluster] = []
        for key, rows_for_key in grouped.items():
            examples: list[dict[str, Any]] = []
            for example_row in rows_for_key[:example_limit]:
                example: dict[str, Any] = {
                    "application_id": example_row["application_id"],
                    "evaluation_id": example_row["evaluation_id"],
                    "subject_kind": example_row["subject_kind"],
                    "subject_id": example_row["subject_id"],
                    "observed_value": example_row["observed_value"],
                    "required_value": example_row["required_value"],
                    "detail": example_row["detail"],
                    "evidence_ids": example_row["evidence_ids"],
                }
                if example_row["subject_kind"] == "response":
                    response = (
                        self.connection.execute(
                            sa.select(
                                application_responses.c.value,
                                application_responses.c.redaction_class,
                                application_responses.c.sensitive,
                            ).where(
                                application_responses.c.response_id == example_row["subject_id"]
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )
                    if response is not None:
                        example["response_value"] = response["value"]
                        example["redaction_class"] = response["redaction_class"]
                        example["sensitive"] = response["sensitive"]
                examples.append(example)
            clusters.append(
                FailureCluster(
                    guardrail_id=key[0],
                    guardrail_class=key[1],
                    reason_code=key[2],
                    stage=key[3],
                    affected_applications=len({row["application_id"] for row in rows_for_key}),
                    evaluation_count=len(rows_for_key),
                    examples=tuple(examples),
                )
            )
        return tuple(clusters)

    def state_counts(self) -> dict[str, int]:
        rows = self.connection.execute(
            sa.select(applications.c.current_state, sa.func.count())
            .group_by(applications.c.current_state)
            .order_by(applications.c.current_state)
        )
        return {str(state): int(count) for state, count in rows}
