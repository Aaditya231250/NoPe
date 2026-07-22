from __future__ import annotations

import re
from typing import cast

from pydantic import JsonValue

from nope.audits.models import AuditFinding, ScoreAudit
from nope.contracts.enums import ClaimType, GuardrailClass, GuardrailReasonCode
from nope.writing.models import (
    AnswerPlan,
    QuestionCategory,
    StructuredDraft,
    WritingQuestion,
)

_TOKEN = re.compile(r"[A-Za-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "do",
        "for",
        "in",
        "is",
        "of",
        "our",
        "tell",
        "the",
        "this",
        "to",
        "us",
        "why",
        "you",
        "your",
    }
)


class FieldConstraintCritic:
    def audit(self, *, answer: str, question: WritingQuestion) -> ScoreAudit:
        length = len(answer)
        violations: list[JsonValue] = []
        if question.required and not answer.strip():
            violations.append("required answer is empty")
        if length < question.minimum_characters:
            violations.append("answer is shorter than minimum_characters")
        if length > question.maximum_characters:
            violations.append("answer exceeds maximum_characters")
        passed = not violations
        return ScoreAudit(
            score=1.0 if passed else 0.0,
            finding=AuditFinding(
                guardrail_id="quality.answer_threshold",
                guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
                reason_code=GuardrailReasonCode.MODEL_OUTPUT_INVALID,
                passed=passed,
                observed_value={"characters": length, "violations": violations},
                required_value={
                    "required": question.required,
                    "minimum_characters": question.minimum_characters,
                    "maximum_characters": question.maximum_characters,
                },
                detail=(
                    "Draft satisfies the frozen field bounds."
                    if passed
                    else "Draft cannot be used because required/length constraints failed."
                ),
            ),
        )


class ConsistencyCritic:
    """Check that the draft remains inside the exact plan and named-company context."""

    def audit(
        self,
        *,
        draft: StructuredDraft,
        question: WritingQuestion,
        plan: AnswerPlan,
    ) -> ScoreAudit:
        planned_fact_ids = {fact.fact_id for fact in plan.candidate_facts}
        planned_evidence_ids = {item.evidence_id for item in plan.company_evidence}
        claimed_fact_ids = {
            fact_id for claim in draft.claims for fact_id in claim.candidate_fact_ids
        }
        claimed_evidence_ids = {
            evidence_id for claim in draft.claims for evidence_id in claim.company_evidence_ids
        }
        unexpected_fact_ids = sorted(claimed_fact_ids.difference(planned_fact_ids))
        unexpected_evidence_ids = sorted(
            claimed_evidence_ids.difference(planned_evidence_ids)
        )
        intent_matches = draft.intent == plan.intent
        company_matches = not (
            plan.category is QuestionCategory.COMPANY_SPECIFIC
            and question.company_name
            and question.company_name.casefold() not in draft.answer.casefold()
        )
        claim_types = {claim.claim_type for claim in draft.claims}
        required_claim_types: set[ClaimType] = set()
        if plan.category is QuestionCategory.COMPANY_SPECIFIC:
            required_claim_types = {ClaimType.COMPANY_FACT, ClaimType.MOTIVATION}
        elif plan.category in {
            QuestionCategory.REUSABLE_PROJECT,
            QuestionCategory.REUSABLE_ROLE_FAMILY,
        }:
            required_claim_types = {ClaimType.CANDIDATE_FACT}
        missing_claim_types = sorted(
            (required_claim_types.difference(claim_types)),
            key=lambda item: item.value,
        )
        passed = not (
            unexpected_fact_ids
            or unexpected_evidence_ids
            or not intent_matches
            or not company_matches
            or missing_claim_types
        )
        return ScoreAudit(
            score=1.0 if passed else 0.0,
            finding=AuditFinding(
                guardrail_id="quality.answer_threshold",
                guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
                reason_code=GuardrailReasonCode.RELEVANCE_SCORE_BELOW_POLICY,
                passed=passed,
                observed_value={
                    "intent_matches": intent_matches,
                    "expected_company_mentioned": company_matches,
                    "unexpected_candidate_fact_ids": cast(list[JsonValue], unexpected_fact_ids),
                    "unexpected_company_evidence_ids": cast(
                        list[JsonValue], unexpected_evidence_ids
                    ),
                    "missing_required_claim_types": [
                        item.value for item in missing_claim_types
                    ],
                },
                required_value={
                    "intent_matches": True,
                    "expected_company_mentioned": True,
                    "unexpected_candidate_fact_ids": [],
                    "unexpected_company_evidence_ids": [],
                    "missing_required_claim_types": [],
                },
                detail=(
                    "Draft is consistent with its frozen answer plan."
                    if passed
                    else "Draft intent, company, or evidence IDs drift from the answer plan."
                ),
            ),
        )


class RelevanceCritic:
    def audit(
        self,
        *,
        draft: StructuredDraft,
        question: WritingQuestion,
        plan: AnswerPlan,
        minimum_score: float,
    ) -> ScoreAudit:
        answer_tokens = _tokens(draft.answer)
        question_tokens = _tokens(
            " ".join(
                value
                for value in (
                    question.label,
                    question.help_text or "",
                    question.role_family or "",
                    question.company_name or "",
                )
                if value
            )
        ).difference(_STOPWORDS)
        claimed_candidate_ids = {
            fact_id for claim in draft.claims for fact_id in claim.candidate_fact_ids
        }
        claimed_company_ids = {
            evidence_id for claim in draft.claims for evidence_id in claim.company_evidence_ids
        }
        planned_candidate_ids = {fact.fact_id for fact in plan.candidate_facts}
        planned_company_ids = {item.evidence_id for item in plan.company_evidence}
        uses_planned_evidence = bool(
            claimed_candidate_ids.intersection(planned_candidate_ids)
            or claimed_company_ids.intersection(planned_company_ids)
        )
        intent_matches = draft.intent == plan.intent
        keyword_overlap = bool(answer_tokens.intersection(question_tokens))
        company_mentioned = bool(
            question.company_name
            and question.company_name.casefold() in draft.answer.casefold()
        )
        score = min(
            1.0,
            (0.40 if intent_matches else 0.0)
            + (0.30 if uses_planned_evidence else 0.0)
            + (0.20 if keyword_overlap else 0.0)
            + (0.10 if company_mentioned else 0.0),
        )
        passed = score >= minimum_score
        return ScoreAudit(
            score=score,
            finding=AuditFinding(
                guardrail_id="quality.answer_threshold",
                guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
                reason_code=GuardrailReasonCode.RELEVANCE_SCORE_BELOW_POLICY,
                passed=passed,
                observed_value={
                    "relevance_score": score,
                    "intent_matches": intent_matches,
                    "uses_planned_evidence": uses_planned_evidence,
                    "question_keyword_overlap": keyword_overlap,
                    "company_mentioned": company_mentioned,
                },
                required_value={"minimum_relevance_score": minimum_score},
                detail=(
                    "Draft meets the frozen relevance threshold."
                    if passed
                    else "Draft does not tie its answer to the requested intent and evidence."
                ),
            ),
        )


def _tokens(value: str) -> frozenset[str]:
    return frozenset(token.casefold() for token in _TOKEN.findall(value))
