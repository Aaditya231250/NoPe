from __future__ import annotations

import pytest

from nope.audits import (
    ConsistencyCritic,
    FieldConstraintCritic,
    RelevanceCritic,
    SimilarityCritic,
    VoiceCritic,
)
from nope.contracts.enums import ClaimType, GuardrailReasonCode
from nope.writing import DraftClaim, StructuredDraft

from ._support import (
    accepted_answer,
    answer_plan,
    voice_profile,
    writing_question,
)

pytestmark = pytest.mark.offline


def test_required_empty_and_overlong_answers_fail_with_model_output_reason() -> None:
    critic = FieldConstraintCritic()

    empty = critic.audit(answer="", question=writing_question(minimum_characters=1))
    overlong = critic.audit(answer="12345", question=writing_question(maximum_characters=4))

    assert empty.finding.passed is False
    assert overlong.finding.passed is False
    assert empty.finding.reason_code is GuardrailReasonCode.MODEL_OUTPUT_INVALID
    assert overlong.finding.reason_code is GuardrailReasonCode.MODEL_OUTPUT_INVALID


def test_banned_and_generic_cover_letter_wording_fails_voice_threshold() -> None:
    result = VoiceCritic().audit(
        answer="I am passionate about this exciting opportunity.",
        profile=voice_profile(),
        minimum_score=0.8,
        previous_answers=(),
        reference_text=None,
    )

    assert result.finding.passed is False
    assert result.finding.reason_code is GuardrailReasonCode.VOICE_SCORE_BELOW_POLICY
    assert result.score < 0.8


def test_cover_letter_greeting_or_closing_is_not_accepted_as_form_prose() -> None:
    result = VoiceCritic().audit(
        answer="Dear Hiring Manager, I built the system. Sincerely, Alex",
        profile=voice_profile(),
        minimum_score=0.8,
        previous_answers=(),
        reference_text=None,
    )

    assert result.finding.passed is False
    assert result.finding.observed_value == {
        "voice_score": 0.0,
        "finding_rule_ids": [
            "cover_letter_boilerplate",
            "cover_letter_boilerplate",
        ],
        "matched_text": ["dear hiring manager", "sincerely"],
    }


def test_similarity_uses_frozen_ceiling_and_does_not_rewrite() -> None:
    answer = accepted_answer()

    result = SimilarityCritic().audit(
        answer=answer,
        previous_answers=(answer,),
        maximum_similarity=0.80,
    )

    assert result.finding.passed is False
    assert result.finding.reason_code is GuardrailReasonCode.SIMILARITY_ABOVE_POLICY
    assert result.finding.observed_value == {"maximum_similarity": 1.0}


def test_wrong_declared_intent_fails_relevance_even_with_fluent_text() -> None:
    answer = accepted_answer()
    company_claim = "Acme builds reliable storage systems."
    motivation_claim = "I want to work on reliable storage."
    candidate_claim = "I built a deterministic queue processor."
    wrong_intent = StructuredDraft(
        intent="unrelated_intent",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-company",
                claim_text=company_claim,
                start_offset=0,
                end_offset=len(company_claim),
                claim_type=ClaimType.COMPANY_FACT,
                company_evidence_ids=("company-evidence-1",),
                confidence=0.9,
            ),
            DraftClaim(
                claim_id="claim-motivation",
                claim_text=motivation_claim,
                start_offset=len(company_claim) + 1,
                end_offset=len(company_claim) + len(motivation_claim) + 1,
                claim_type=ClaimType.MOTIVATION,
                confidence=0.9,
            ),
            DraftClaim(
                claim_id="claim-candidate",
                claim_text=candidate_claim,
                start_offset=len(company_claim) + len(motivation_claim) + 2,
                end_offset=len(answer),
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=("fact-queue",),
                confidence=0.95,
            ),
        ),
    )

    result = RelevanceCritic().audit(
        draft=wrong_intent,
        question=writing_question(),
        plan=answer_plan(),
        minimum_score=0.70,
    )

    assert result.finding.passed is False
    assert result.finding.reason_code is GuardrailReasonCode.RELEVANCE_SCORE_BELOW_POLICY


def test_consistency_critic_rejects_intent_or_named_company_drift() -> None:
    answer = "I built a deterministic queue processor."
    draft = StructuredDraft(
        intent="unrelated_intent",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-candidate",
                claim_text=answer,
                start_offset=0,
                end_offset=len(answer),
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=("fact-queue",),
                confidence=0.95,
            ),
        ),
    )

    result = ConsistencyCritic().audit(
        draft=draft,
        question=writing_question(),
        plan=answer_plan(),
    )

    assert result.finding.passed is False
    assert result.finding.observed_value == {
        "intent_matches": False,
        "expected_company_mentioned": False,
        "unexpected_candidate_fact_ids": [],
        "unexpected_company_evidence_ids": [],
        "missing_required_claim_types": ["company_fact", "motivation"],
    }
