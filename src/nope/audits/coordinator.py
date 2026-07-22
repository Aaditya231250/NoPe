from __future__ import annotations

from datetime import datetime

from nope.audits.consistency import (
    ConsistencyCritic,
    FieldConstraintCritic,
    RelevanceCritic,
)
from nope.audits.models import AuditFinding
from nope.audits.similarity import SimilarityCritic
from nope.audits.truth import TruthCritic
from nope.audits.voice import VoiceCritic
from nope.contracts.enums import AnswerDecision
from nope.contracts.writing import (
    GroundedAnswer,
    GuardrailEvaluation,
    ProposedResponse,
)
from nope.writing._hashing import canonical_sha256
from nope.writing.models import AnswerPlan, StructuredDraft, WritingRequest


class AuditCoordinator:
    """Run deterministic specialist critics and materialize frozen evaluations."""

    def __init__(self) -> None:
        self._truth = TruthCritic()
        self._voice = VoiceCritic()
        self._constraints = FieldConstraintCritic()
        self._consistency = ConsistencyCritic()
        self._relevance = RelevanceCritic()
        self._similarity = SimilarityCritic()

    def audit(
        self,
        *,
        request: WritingRequest,
        plan: AnswerPlan,
        response: ProposedResponse,
        draft: StructuredDraft,
        evaluated_at: datetime,
    ) -> tuple[GroundedAnswer, tuple[GuardrailEvaluation, ...]]:
        truth = self._truth.audit(draft=draft, plan=plan, policy=request.policy)
        voice = self._voice.audit(
            answer=draft.answer,
            profile=request.voice_profile,
            minimum_score=request.policy.minimum_voice_score,
            previous_answers=request.previous_answers,
            reference_text=request.reference_text,
        )
        constraints = self._constraints.audit(answer=draft.answer, question=request.question)
        consistency = self._consistency.audit(
            draft=draft,
            question=request.question,
            plan=plan,
        )
        relevance = self._relevance.audit(
            draft=draft,
            question=request.question,
            plan=plan,
            minimum_score=request.policy.minimum_relevance_score,
        )
        similarity = self._similarity.audit(
            answer=draft.answer,
            previous_answers=request.previous_answers,
            maximum_similarity=request.policy.maximum_similarity,
        )
        findings = (
            *truth.findings,
            constraints.finding,
            consistency.finding,
            voice.finding,
            relevance.finding,
            similarity.finding,
        )
        evaluations = tuple(
            _materialize_evaluation(
                response=response,
                finding=finding,
                policy_sha256=request.policy.policy_sha256,
                evaluator_version=request.policy.evaluator_version,
                evaluated_at=evaluated_at,
                sequence=sequence,
            )
            for sequence, finding in enumerate(findings)
        )
        decision = (
            AnswerDecision.USE
            if all(evaluation.passed for evaluation in evaluations)
            else AnswerDecision.SKIP_APPLICATION
        )
        unsupported_claims = tuple(
            dict.fromkeys(
                (
                    *truth.unsupported_claims,
                    *(f"unverified provenance: {item}" for item in truth.unverified_ids),
                )
            )
        )
        valid_fact_ids = {
            fact_id for claim in truth.valid_claims for fact_id in claim.candidate_fact_ids
        }
        facts = {fact.fact_id: fact for fact in plan.candidate_facts}
        sensitive_claims = tuple(
            sorted(
                facts[fact_id].claim
                for fact_id in valid_fact_ids
                if facts[fact_id].sensitivity.casefold()
                not in {"none", "normal", "nonsensitive", "non_sensitive", "public"}
            )
        )
        answer_digest = canonical_sha256(
            {"response_id": response.response_id, "evaluations": evaluations}
        )
        answer_id = f"answer-{answer_digest[:24]}"
        confidence = min(
            truth.score,
            constraints.score,
            consistency.score,
            voice.score,
            relevance.score,
            similarity.score,
        )
        answer = GroundedAnswer(
            answer_id=answer_id,
            response_id=response.response_id,
            question_id=response.question_id,
            intent=plan.intent,
            answer=draft.answer,
            claims=truth.valid_claims,
            unsupported_claims=unsupported_claims,
            sensitive_claims=sensitive_claims,
            voice_score=voice.score,
            relevance_score=relevance.score,
            truth_score=truth.score,
            confidence=confidence,
            decision=decision,
        )
        return answer, evaluations


def _materialize_evaluation(
    *,
    response: ProposedResponse,
    finding: AuditFinding,
    policy_sha256: str,
    evaluator_version: str,
    evaluated_at: datetime,
    sequence: int,
) -> GuardrailEvaluation:
    digest = canonical_sha256(
        {
            "response_id": response.response_id,
            "guardrail_id": finding.guardrail_id,
            "reason_code": finding.reason_code,
            "sequence": sequence,
            "evaluator_version": evaluator_version,
        }
    )
    return GuardrailEvaluation(
        evaluation_id=f"evaluation-{digest[:24]}",
        application_id=response.application_id,
        stage="answer_audit",
        guardrail_id=finding.guardrail_id,
        guardrail_class=finding.guardrail_class,
        subject_kind="response",
        subject_id=response.response_id,
        passed=finding.passed,
        observed_value=finding.observed_value,
        required_value=finding.required_value,
        reason_code=finding.reason_code,
        detail=finding.detail,
        evidence_ids=finding.evidence_ids,
        policy_sha256=policy_sha256,
        evaluator_version=evaluator_version,
        evaluated_at=evaluated_at,
    )
