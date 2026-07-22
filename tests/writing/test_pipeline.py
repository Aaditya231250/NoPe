from __future__ import annotations

import pytest

from nope.contracts.enums import AnswerDecision, ClaimType, GuardrailReasonCode
from nope.providers.errors import ModelOutputValidationError, ProviderTimeoutError
from nope.providers.model.mock import MockFailure, MockModelGateway
from nope.writing import (
    ApplicationWriter,
    DraftClaim,
    ProseGenerationDeniedError,
    StructuredDraft,
    WritingDraftCache,
    WritingPipeline,
)

from ._support import (
    FixedClock,
    RecordingSink,
    accepted_draft,
    writing_question,
    writing_request,
)

pytestmark = pytest.mark.offline


def _pipeline(
    gateway: MockModelGateway,
    sink: RecordingSink,
    *,
    cache: WritingDraftCache | None = None,
) -> WritingPipeline:
    return WritingPipeline(
        writer=ApplicationWriter(gateway, cache=cache),
        sink=sink,
        clock=FixedClock(),
    )


@pytest.mark.asyncio
async def test_accepted_draft_is_persisted_before_all_passing_evaluations() -> None:
    gateway = MockModelGateway({"call-writing-1": accepted_draft().model_dump(mode="json")})
    sink = RecordingSink()

    outcome = await _pipeline(gateway, sink).prepare(writing_request())

    assert sink.events == ["response", "audit"]
    assert sink.responses == [outcome.response]
    assert sink.answers == [outcome.answer]
    assert outcome.answer.decision is AnswerDecision.USE
    assert outcome.answer.answer == accepted_draft().answer
    assert outcome.answer.truth_score == 1.0
    assert len(outcome.evaluations) == 7
    assert all(evaluation.passed for evaluation in outcome.evaluations)
    assert all(
        evaluation.subject_id == outcome.response.response_id
        for evaluation in outcome.evaluations
    )
    assert gateway.counters.snapshot().requests == 1
    assert outcome.model_calls == 1


@pytest.mark.asyncio
async def test_exact_unsupported_response_and_reason_survive_rejection_without_retry() -> None:
    failed_text = "I led a global launch."
    fixture = StructuredDraft(
        intent="company_role_motivation",
        answer=failed_text,
        claims=(),
    )
    gateway = MockModelGateway({"call-writing-1": fixture.model_dump(mode="json")})
    sink = RecordingSink()

    outcome = await _pipeline(gateway, sink).prepare(writing_request())

    assert outcome.response.value == failed_text
    assert sink.responses[0].value == failed_text
    assert outcome.answer.decision is AnswerDecision.SKIP_APPLICATION
    rejection = next(
        evaluation
        for evaluation in outcome.evaluations
        if evaluation.reason_code is GuardrailReasonCode.ANSWER_UNSUPPORTED_CLAIM
    )
    assert rejection.passed is False
    assert rejection.subject_id == outcome.response.response_id
    assert rejection.observed_value == {
        "unsupported_claims": [
            "uncovered answer text near 'I led a global launch.'",
            "prohibited candidate phrasing: 'I led a global launch'",
        ]
    }
    assert gateway.counters.snapshot().requests == 1
    assert outcome.model_calls == 1


@pytest.mark.asyncio
async def test_unverifiable_candidate_fact_is_stored_then_rejected() -> None:
    failed_text = "I served millions of users."
    fixture = StructuredDraft(
        intent="company_role_motivation",
        answer=failed_text,
        claims=(
            DraftClaim(
                claim_id="claim-unverified",
                claim_text=failed_text,
                start_offset=0,
                end_offset=len(failed_text),
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=("fact-unverified",),
                confidence=0.5,
            ),
        ),
    )
    gateway = MockModelGateway({"call-writing-1": fixture.model_dump(mode="json")})
    sink = RecordingSink()

    outcome = await _pipeline(gateway, sink).prepare(writing_request())

    rejection = next(
        evaluation
        for evaluation in outcome.evaluations
        if evaluation.reason_code is GuardrailReasonCode.ANSWER_UNVERIFIED_FACT
    )
    assert sink.events == ["response", "audit"]
    assert outcome.response.value == failed_text
    assert outcome.response.candidate_fact_ids == ("fact-unverified",)
    assert rejection.passed is False
    assert rejection.observed_value == {
        "unverified_fact_or_evidence_ids": ["fact-unverified"]
    }
    assert outcome.answer.decision is AnswerDecision.SKIP_APPLICATION


@pytest.mark.asyncio
async def test_required_and_length_bounds_reject_exact_draft_without_second_pass() -> None:
    gateway = MockModelGateway({"call-writing-1": accepted_draft().model_dump(mode="json")})
    sink = RecordingSink()
    request = writing_request(
        question=writing_question(maximum_characters=40, minimum_characters=1)
    )

    outcome = await _pipeline(gateway, sink).prepare(request)

    rejection = next(
        evaluation
        for evaluation in outcome.evaluations
        if evaluation.reason_code is GuardrailReasonCode.MODEL_OUTPUT_INVALID
    )
    assert rejection.passed is False
    assert rejection.observed_value == {
        "characters": len(accepted_draft().answer),
        "violations": ["answer exceeds maximum_characters"],
    }
    assert outcome.response.value == accepted_draft().answer
    assert gateway.counters.snapshot().requests == 1


@pytest.mark.asyncio
async def test_banned_boilerplate_is_preserved_and_fails_voice_guardrail() -> None:
    failed_text = "I am passionate about Acme."
    fixture = StructuredDraft(
        intent="company_role_motivation",
        answer=failed_text,
        claims=(
            DraftClaim(
                claim_id="claim-motivation",
                claim_text=failed_text,
                start_offset=0,
                end_offset=len(failed_text),
                claim_type=ClaimType.MOTIVATION,
                confidence=0.8,
            ),
        ),
    )
    gateway = MockModelGateway({"call-writing-1": fixture.model_dump(mode="json")})
    sink = RecordingSink()

    outcome = await _pipeline(gateway, sink).prepare(writing_request())

    rejection = next(
        evaluation
        for evaluation in outcome.evaluations
        if evaluation.reason_code is GuardrailReasonCode.VOICE_SCORE_BELOW_POLICY
    )
    assert rejection.passed is False
    assert outcome.response.value == failed_text
    assert outcome.answer.decision is AnswerDecision.SKIP_APPLICATION


@pytest.mark.asyncio
async def test_sensitive_required_question_never_reaches_model_or_prose_persistence() -> None:
    gateway = MockModelGateway({})
    sink = RecordingSink()
    request = writing_request(
        question=writing_question(label="Will you require visa sponsorship?", required=True)
    )

    with pytest.raises(ProseGenerationDeniedError, match="frozen autonomy policy"):
        await _pipeline(gateway, sink).prepare(request)

    assert gateway.counters.snapshot().requests == 0
    assert sink.events == []


@pytest.mark.asyncio
async def test_model_timeout_is_not_retried_or_converted_to_an_empty_answer() -> None:
    gateway = MockModelGateway({}, failures={"call-writing-1": MockFailure.TIMEOUT})
    sink = RecordingSink()

    with pytest.raises(ProviderTimeoutError, match="deterministic mock timeout"):
        await _pipeline(gateway, sink).prepare(writing_request())

    assert gateway.counters.snapshot().requests == 1
    assert sink.events == []


@pytest.mark.asyncio
async def test_malformed_model_output_is_not_retried_or_partially_persisted() -> None:
    gateway = MockModelGateway(
        {
            "call-writing-1": {
                "intent": "company_role_motivation",
                "answer": "missing claims field is allowed by default",
                "invented_control": "rewrite until accepted",
            }
        }
    )
    sink = RecordingSink()

    with pytest.raises(ModelOutputValidationError, match="StructuredDraft"):
        await _pipeline(gateway, sink).prepare(writing_request())

    assert gateway.counters.snapshot().requests == 1
    assert sink.events == []


@pytest.mark.asyncio
async def test_response_persistence_failure_stops_before_audit() -> None:
    gateway = MockModelGateway({"call-writing-1": accepted_draft().model_dump(mode="json")})
    sink = RecordingSink(fail_response=True)

    with pytest.raises(RuntimeError, match="response persistence failed"):
        await _pipeline(gateway, sink).prepare(writing_request())

    assert sink.events == ["response"]
    assert sink.answers == []
    assert sink.evaluations == []
    assert gateway.counters.snapshot().requests == 1


@pytest.mark.asyncio
async def test_audit_persistence_failure_keeps_response_and_stops_pipeline() -> None:
    gateway = MockModelGateway({"call-writing-1": accepted_draft().model_dump(mode="json")})
    sink = RecordingSink(fail_audit=True)

    with pytest.raises(RuntimeError, match="audit persistence failed"):
        await _pipeline(gateway, sink).prepare(writing_request())

    assert sink.events == ["response", "audit"]
    assert sink.responses[0].value == accepted_draft().answer
    assert sink.answers == []
    assert gateway.counters.snapshot().requests == 1


@pytest.mark.asyncio
async def test_writing_cache_reuses_draft_but_repersists_and_reaudits_per_application() -> None:
    gateway = MockModelGateway({"call-writing-1": accepted_draft().model_dump(mode="json")})
    cache = WritingDraftCache()
    first_sink = RecordingSink()
    second_sink = RecordingSink()

    first = await _pipeline(gateway, first_sink, cache=cache).prepare(writing_request())
    second_question = writing_question(application_id="application-2")
    second = await _pipeline(gateway, second_sink, cache=cache).prepare(
        writing_request(call_id="call-writing-2", question=second_question)
    )

    assert first.from_writing_cache is False
    assert second.from_writing_cache is True
    assert first.answer.answer == second.answer.answer
    assert first.response.application_id == "application-1"
    assert second.response.application_id == "application-2"
    assert first.response.response_id != second.response.response_id
    assert second.response.model_call_id is None
    assert second_sink.events == ["response", "audit"]
    assert gateway.counters.snapshot().requests == 1
