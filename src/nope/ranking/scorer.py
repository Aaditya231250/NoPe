from __future__ import annotations

from datetime import datetime

from nope.contracts.base import ContractModel
from nope.contracts.enums import EligibilityOutcome, FitTier
from nope.contracts.scoring import FitComponents, FitScore
from nope.policy.models import FitTierPolicy
from nope.policy.reasons import FitReasonCode


class FitAssessment(ContractModel):
    """Evidence-backed component assessment; intentionally contains no tier field."""

    components: FitComponents
    rationale: tuple[str, ...]
    candidate_fact_ids: tuple[str, ...]
    research_evidence_ids: tuple[str, ...]


def weighted_total(assessment: FitAssessment) -> float:
    return float(
        sum(
            getattr(assessment.components, component) * weight
            for component, weight in FitScore.WEIGHTS.items()
        )
    )


def provisional_tier(assessment: FitAssessment, policy: FitTierPolicy) -> FitTier:
    """Compute a policy tier before resolving the sponsorship-only research exception."""

    total = weighted_total(assessment)
    if total >= policy.tier_a_minimum:
        return FitTier.A
    if total >= policy.tier_b_minimum:
        return FitTier.B
    if total >= policy.tier_c_minimum:
        return FitTier.C
    return FitTier.REJECT


def rank_fit(
    *,
    score_id: str,
    job_id: str,
    assessment: FitAssessment,
    eligibility_outcome: EligibilityOutcome,
    policy: FitTierPolicy,
    scorer_version: str,
    scored_at: datetime,
) -> FitScore:
    """Compute weighted total and tier solely from frozen code and policy."""

    total = weighted_total(assessment)
    tier, reason = determine_tier(
        total=total,
        eligibility_outcome=eligibility_outcome,
        policy=policy,
    )
    return FitScore(
        score_id=score_id,
        job_id=job_id,
        components=assessment.components,
        total=total,
        tier=tier,
        rationale=(*assessment.rationale, reason.value),
        candidate_fact_ids=assessment.candidate_fact_ids,
        research_evidence_ids=assessment.research_evidence_ids,
        scorer_version=scorer_version,
        scored_at=scored_at,
    )


def determine_tier(
    *,
    total: float,
    eligibility_outcome: EligibilityOutcome,
    policy: FitTierPolicy,
) -> tuple[FitTier, FitReasonCode]:
    if eligibility_outcome not in {
        EligibilityOutcome.ELIGIBLE,
        EligibilityOutcome.ELIGIBLE_STRETCH,
    }:
        return FitTier.REJECT, FitReasonCode.INELIGIBLE

    if total >= policy.tier_a_minimum:
        return FitTier.A, FitReasonCode.TIER_A
    if eligibility_outcome is EligibilityOutcome.ELIGIBLE_STRETCH:
        return FitTier.REJECT, FitReasonCode.STRETCH_REQUIRES_TIER_A
    if total >= policy.tier_b_minimum:
        return FitTier.B, FitReasonCode.TIER_B
    if total >= policy.tier_c_minimum:
        return FitTier.C, FitReasonCode.TIER_C
    return FitTier.REJECT, FitReasonCode.BELOW_MINIMUM_SCORE
