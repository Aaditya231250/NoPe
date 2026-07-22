from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine

from nope.contracts.enums import (
    AnswerDecision,
    ApplicationState,
    GuardrailClass,
    GuardrailReasonCode,
)
from nope.contracts.forms import ApplicationQuestion
from nope.contracts.writing import GroundedAnswer, GuardrailEvaluation, ProposedResponse
from nope.persistence.models import ApplicationRecord
from nope.persistence.repositories import LedgerIntegrityError
from nope.persistence.uow import UnitOfWork
from nope.reporting.export import generate_reports

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 9, 30, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64
SECRET_RESPONSE = "Asian — authorization note: private-value-9831\nsecond line preserved"


def _response() -> ProposedResponse:
    return ProposedResponse(
        response_id="response-1",
        application_id="application-1",
        question_id="question-1",
        value=SECRET_RESPONSE,
        source="autonomy",
        sensitive=True,
        candidate_fact_ids=("fact-demographic",),
        created_at=NOW + timedelta(seconds=1),
    )


def _evaluation(*, subject_id: str = "response-1") -> GuardrailEvaluation:
    return GuardrailEvaluation(
        evaluation_id="evaluation-1",
        application_id="application-1",
        stage="answer_audit",
        guardrail_id="sensitive-exact-option-v1",
        guardrail_class=GuardrailClass.FROZEN_POLICY,
        subject_kind="response",
        subject_id=subject_id,
        passed=False,
        observed_value={"answer": SECRET_RESPONSE, "option_match": False},
        required_value={"option_match": True},
        reason_code=GuardrailReasonCode.SENSITIVE_POLICY_VALUE_MISSING,
        detail=f"Exact option missing for {SECRET_RESPONSE}",
        evidence_ids=("policy-1",),
        policy_sha256=SHA_B,
        evaluator_version="guardrail-v1",
        evaluated_at=NOW + timedelta(seconds=2),
    )


def _seed_application_question(
    engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    with UnitOfWork(engine) as ledger:
        ledger.create_application(
            application_factory(state=ApplicationState.FORM_MAPPED)
        )
        ledger.insert_question(
            ApplicationQuestion(
                question_id="question-1",
                application_id="application-1",
                stable_key="race_ethnicity",
                label="Race / ethnicity",
                help_text=None,
                kind="select",
                required=True,
                options=("Asian", "Prefer not to say"),
                semantic_key="demographics.race_ethnicity",
                sensitive=True,
                form_signature=SHA_A,
            )
        )


def test_exact_failed_response_and_structured_reason_round_trip_separately(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_application_question(seeded_ledger_engine, application_factory)

    # The raw proposal is committed before any evaluator decision exists.
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.record_proposed_response(_response(), redaction_class="demographic")
    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.proposed_response_value("response-1") == SECRET_RESPONSE
        assert ledger.failure_clusters() == ()

    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.record_guardrail_evaluation(_evaluation())
    with UnitOfWork(seeded_ledger_engine) as ledger:
        clusters = ledger.failure_clusters()
        assert ledger.proposed_response_value("response-1") == SECRET_RESPONSE

    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster.reason_code == "SENSITIVE_POLICY_VALUE_MISSING"
    assert cluster.examples[0]["response_value"] == SECRET_RESPONSE
    assert cluster.examples[0]["observed_value"]["answer"] == SECRET_RESPONSE
    assert cluster.examples[0]["required_value"] == {"option_match": True}


def test_guardrail_cannot_point_at_an_unpersisted_response_and_keeps_prior_value(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_application_question(seeded_ledger_engine, application_factory)
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.record_proposed_response(_response(), redaction_class="demographic")

    with pytest.raises(LedgerIntegrityError, match="persisted response"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.record_guardrail_evaluation(_evaluation(subject_id="not-recorded"))

    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.proposed_response_value("response-1") == SECRET_RESPONSE


def test_grounded_answer_must_preserve_the_exact_proposed_response(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_application_question(seeded_ledger_engine, application_factory)
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.record_proposed_response(_response(), redaction_class="demographic")

    mismatched = GroundedAnswer(
        answer_id="answer-1",
        response_id="response-1",
        question_id="question-1",
        intent="demographic",
        answer="a lossy replacement",
        claims=(),
        unsupported_claims=("policy mismatch",),
        sensitive_claims=("demographic",),
        voice_score=1.0,
        relevance_score=1.0,
        truth_score=0.0,
        confidence=1.0,
        decision=AnswerDecision.SKIP_APPLICATION,
    )
    with pytest.raises(LedgerIntegrityError, match="exact proposed response"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.record_grounded_answer(
                mismatched,
                application_id="application-1",
                evaluator_version="answer-v1",
                created_at=NOW,
            )


def test_reports_are_deterministic_and_never_emit_sensitive_failure_values(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
    tmp_path: Path,
) -> None:
    _seed_application_question(seeded_ledger_engine, application_factory)
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.record_proposed_response(_response(), redaction_class="demographic")
        ledger.record_guardrail_evaluation(_evaluation())

    first = generate_reports(
        seeded_ledger_engine,
        tmp_path / "first",
        generated_at=NOW,
    )
    second = generate_reports(
        seeded_ledger_engine,
        tmp_path / "second",
        generated_at=NOW,
    )

    for artifact_name in ("summary_json", "failures_csv", "html", "manifest"):
        first_bytes = first[artifact_name].read_bytes()
        second_bytes = second[artifact_name].read_bytes()
        assert first_bytes == second_bytes
        assert SECRET_RESPONSE.encode() not in first_bytes
        assert b"private-value-9831" not in first_bytes

    summary = first["summary_json"].read_text(encoding="utf-8")
    assert "[REDACTED:demographic:" in summary
    assert "SENSITIVE_POLICY_VALUE_MISSING" in summary


def test_reports_redact_exact_values_for_non_response_subjects(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
    tmp_path: Path,
) -> None:
    _seed_application_question(seeded_ledger_engine, application_factory)
    evaluation = _evaluation().model_copy(
        update={
            "evaluation_id": "evaluation-mapping",
            "subject_kind": "mapping",
            "subject_id": "mapping-1",
            "observed_value": {"private": "mapping-secret-771"},
            "required_value": {"private": "required-secret-772"},
            "detail": "mapping-detail-secret-773",
        }
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.record_guardrail_evaluation(evaluation)

    artifacts = generate_reports(
        seeded_ledger_engine,
        tmp_path / "report",
        generated_at=NOW,
    )
    combined = b"\n".join(path.read_bytes() for path in artifacts.values())
    assert b"mapping-secret-771" not in combined
    assert b"required-secret-772" not in combined
    assert b"mapping-detail-secret-773" not in combined
    assert b"[REDACTED:sensitive:" in combined
