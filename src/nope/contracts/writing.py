from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, model_validator

from nope.contracts.base import Confidence, ContractModel, JsonPayload, Score, Sha256
from nope.contracts.enums import (
    AnswerDecision,
    ClaimType,
    GuardrailClass,
    GuardrailReasonCode,
)


class ProposedResponse(ContractModel):
    response_id: str
    application_id: str
    question_id: str
    value: JsonPayload
    source: Literal["model", "autonomy", "candidate_fact", "deterministic"]
    sensitive: bool
    candidate_fact_ids: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    prompt_sha256: Sha256 | None = None
    model_call_id: str | None = None
    created_at: AwareDatetime


class GroundedClaim(ContractModel):
    claim_id: str
    claim_text: str
    start_offset: int
    end_offset: int
    claim_type: ClaimType
    candidate_fact_ids: tuple[str, ...] = ()
    company_evidence_ids: tuple[str, ...] = ()
    confidence: Confidence

    @model_validator(mode="after")
    def validate_evidence_shape(self) -> GroundedClaim:
        if self.start_offset < 0 or self.end_offset <= self.start_offset:
            raise ValueError("claim offsets must describe a non-empty forward span")
        if self.claim_type is ClaimType.CANDIDATE_FACT and not self.candidate_fact_ids:
            raise ValueError("candidate factual claims require candidate fact IDs")
        if self.claim_type is ClaimType.COMPANY_FACT and not self.company_evidence_ids:
            raise ValueError("company factual claims require company evidence IDs")
        return self


class GroundedAnswer(ContractModel):
    answer_id: str
    response_id: str
    question_id: str
    intent: str
    answer: str
    claims: tuple[GroundedClaim, ...]
    unsupported_claims: tuple[str, ...] = ()
    sensitive_claims: tuple[str, ...] = ()
    voice_score: Score
    relevance_score: Score
    truth_score: Score
    confidence: Confidence
    decision: AnswerDecision

    @model_validator(mode="after")
    def validate_claim_spans(self) -> GroundedAnswer:
        previous_end = 0
        for claim in self.claims:
            if claim.end_offset > len(self.answer):
                raise ValueError("claim span exceeds answer length")
            if claim.start_offset < previous_end:
                raise ValueError("claim spans must be ordered and non-overlapping")
            if self.answer[claim.start_offset : claim.end_offset] != claim.claim_text:
                raise ValueError("claim text does not match the declared answer span")
            previous_end = claim.end_offset
        if self.decision is AnswerDecision.USE and self.unsupported_claims:
            raise ValueError("a usable answer cannot contain unsupported claims")
        return self


class GuardrailEvaluation(ContractModel):
    evaluation_id: str
    application_id: str
    stage: str
    guardrail_id: str
    guardrail_class: GuardrailClass
    subject_kind: Literal["response", "answer", "mapping", "fill", "policy", "browser"]
    subject_id: str
    passed: bool
    observed_value: JsonPayload
    required_value: JsonPayload
    reason_code: GuardrailReasonCode
    detail: str
    evidence_ids: tuple[str, ...] = ()
    policy_sha256: Sha256
    evaluator_version: str
    evaluated_at: AwareDatetime
