from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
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
from nope.persistence.schema_v1 import application_answers, guardrail_evaluations
from nope.persistence.uow import UnitOfWork
from nope.persistence.writing_sink import SqliteWritingAuditSink

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64
FAILED_TEXT = "I led an unsupported global launch."


def _response() -> ProposedResponse:
    return ProposedResponse(
        response_id="writing-response-1",
        application_id="application-1",
        question_id="writing-question-1",
        value=FAILED_TEXT,
        source="model",
        sensitive=False,
        prompt_sha256=SHA_A,
        model_call_id="model-call-1",
        created_at=NOW,
    )


def _answer() -> GroundedAnswer:
    return GroundedAnswer(
        answer_id="writing-answer-1",
        response_id="writing-response-1",
        question_id="writing-question-1",
        intent="company_role_motivation",
        answer=FAILED_TEXT,
        claims=(),
        unsupported_claims=(FAILED_TEXT,),
        sensitive_claims=(),
        voice_score=1.0,
        relevance_score=0.0,
        truth_score=0.0,
        confidence=0.0,
        decision=AnswerDecision.SKIP_APPLICATION,
    )


def _evaluation(*, evaluation_id: str = "writing-evaluation-1") -> GuardrailEvaluation:
    return GuardrailEvaluation(
        evaluation_id=evaluation_id,
        application_id="application-1",
        stage="answer_audit",
        guardrail_id="truth.no_fabricated_candidate_claims",
        guardrail_class=GuardrailClass.IMMUTABLE_SAFETY,
        subject_kind="response",
        subject_id="writing-response-1",
        passed=False,
        observed_value={"unsupported_claims": [FAILED_TEXT]},
        required_value={"unsupported_claims": []},
        reason_code=GuardrailReasonCode.ANSWER_UNSUPPORTED_CLAIM,
        detail="Unsupported exact draft",
        policy_sha256=SHA_B,
        evaluator_version="writing-audits-v1",
        evaluated_at=NOW + timedelta(seconds=1),
    )


def _seed_question(
    engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    with UnitOfWork(engine) as ledger:
        ledger.create_application(
            application_factory(state=ApplicationState.FORM_MAPPED)
        )
        ledger.insert_question(
            ApplicationQuestion(
                question_id="writing-question-1",
                application_id="application-1",
                stable_key="motivation",
                label="Why this company?",
                help_text=None,
                kind="textarea",
                required=True,
                semantic_key="company_motivation",
                sensitive=False,
                form_signature=SHA_A,
            )
        )


@pytest.mark.asyncio
async def test_sink_commits_exact_response_before_atomic_audit_transaction(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_question(seeded_ledger_engine, application_factory)
    sink = SqliteWritingAuditSink(seeded_ledger_engine)

    await sink.record_proposed_response(_response())
    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.proposed_response_value("writing-response-1") == FAILED_TEXT

    await sink.record_answer_and_evaluations(_answer(), (_evaluation(),))
    with seeded_ledger_engine.connect() as connection:
        assert connection.scalar(
            sa.select(sa.func.count()).select_from(application_answers)
        ) == 1
        stored = connection.execute(sa.select(guardrail_evaluations)).mappings().one()
        assert stored["observed_value"] == {"unsupported_claims": [FAILED_TEXT]}


@pytest.mark.asyncio
async def test_failed_audit_transaction_keeps_response_but_rolls_back_answer_and_findings(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_question(seeded_ledger_engine, application_factory)
    sink = SqliteWritingAuditSink(seeded_ledger_engine)
    await sink.record_proposed_response(_response())
    duplicate = _evaluation()

    with pytest.raises(LedgerIntegrityError, match="guardrail evaluation insert failed"):
        await sink.record_answer_and_evaluations(_answer(), (duplicate, duplicate))

    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.proposed_response_value("writing-response-1") == FAILED_TEXT
    with seeded_ledger_engine.connect() as connection:
        assert connection.scalar(
            sa.select(sa.func.count()).select_from(application_answers)
        ) == 0
        assert connection.scalar(
            sa.select(sa.func.count()).select_from(guardrail_evaluations)
        ) == 0
