from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from nope.contracts.enums import (
    AnswerDecision,
    ClaimType,
    GuardrailClass,
    GuardrailReasonCode,
)
from nope.contracts.writing import (
    GroundedAnswer,
    GroundedClaim,
    GuardrailEvaluation,
    ProposedResponse,
)

pytestmark = pytest.mark.offline

SHA = "a" * 64
NOW = datetime(2026, 7, 22, tzinfo=UTC)


def candidate_claim(answer: str) -> GroundedClaim:
    text = "built telemetry tooling"
    start = answer.index(text)
    return GroundedClaim(
        claim_id="claim-1",
        claim_text=text,
        start_offset=start,
        end_offset=start + len(text),
        claim_type=ClaimType.CANDIDATE_FACT,
        candidate_fact_ids=("fact-1",),
        confidence=0.95,
    )


def test_claim_span_must_exactly_match_answer() -> None:
    answer = "I built telemetry tooling during my internship."
    claim = candidate_claim(answer)

    grounded = GroundedAnswer(
        answer_id="answer-1",
        response_id="response-1",
        question_id="question-1",
        intent="experience",
        answer=answer,
        claims=(claim,),
        voice_score=0.9,
        relevance_score=0.9,
        truth_score=1.0,
        confidence=0.95,
        decision=AnswerDecision.USE,
    )

    assert grounded.claims[0].candidate_fact_ids == ("fact-1",)


def test_usable_answer_rejects_unsupported_claims() -> None:
    answer = "I built telemetry tooling during my internship."

    with pytest.raises(ValidationError, match="usable answer"):
        GroundedAnswer(
            answer_id="answer-1",
            response_id="response-1",
            question_id="question-1",
            intent="experience",
            answer=answer,
            claims=(candidate_claim(answer),),
            unsupported_claims=("served millions of users",),
            voice_score=0.9,
            relevance_score=0.9,
            truth_score=0.5,
            confidence=0.6,
            decision=AnswerDecision.USE,
        )


def test_failed_response_and_exact_guardrail_reason_are_preservable() -> None:
    response = ProposedResponse(
        response_id="response-failed-1",
        application_id="application-1",
        question_id="question-1",
        value="I led a global launch.",
        source="model",
        sensitive=False,
        prompt_sha256=SHA,
        model_call_id="model-call-1",
        created_at=NOW,
    )
    rejection = GuardrailEvaluation(
        evaluation_id="evaluation-1",
        application_id=response.application_id,
        stage="answer_audit",
        guardrail_id="truth.claim_provenance",
        guardrail_class=GuardrailClass.EVIDENCE_GAP,
        subject_kind="response",
        subject_id=response.response_id,
        passed=False,
        observed_value={"unsupported_claims": ["global launch"]},
        required_value={"unsupported_claims": []},
        reason_code=GuardrailReasonCode.ANSWER_UNSUPPORTED_CLAIM,
        detail="No verified candidate fact supports the scope of the claim.",
        policy_sha256=SHA,
        evaluator_version="gate1",
        evaluated_at=NOW,
    )

    assert response.value == "I led a global launch."
    assert rejection.subject_id == response.response_id
    assert rejection.passed is False
    assert rejection.reason_code is GuardrailReasonCode.ANSWER_UNSUPPORTED_CLAIM
