from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from nope.contracts.enums import EligibilityOutcome, FitTier
from nope.contracts.scoring import FitComponents
from nope.policy.models import FitTierPolicy
from nope.policy.reasons import FitReasonCode
from nope.ranking import FitAssessment, determine_tier, provisional_tier, rank_fit

pytestmark = pytest.mark.offline


@pytest.mark.parametrize(
    ("total", "expected"),
    [
        (0.88, FitTier.A),
        (0.80, FitTier.B),
        (0.72, FitTier.C),
        (0.719999, FitTier.REJECT),
    ],
)
def test_frozen_tier_boundaries(total: float, expected: FitTier) -> None:
    tier, _ = determine_tier(
        total=total,
        eligibility_outcome=EligibilityOutcome.ELIGIBLE,
        policy=FitTierPolicy(),
    )

    assert tier is expected


def test_three_year_stretch_must_earn_tier_a() -> None:
    tier, reason = determine_tier(
        total=0.87,
        eligibility_outcome=EligibilityOutcome.ELIGIBLE_STRETCH,
        policy=FitTierPolicy(),
    )

    assert tier is FitTier.REJECT
    assert reason is FitReasonCode.STRETCH_REQUIRES_TIER_A


def test_ineligible_job_cannot_be_rescued_by_high_score() -> None:
    tier, reason = determine_tier(
        total=1.0,
        eligibility_outcome=EligibilityOutcome.RESEARCH_REQUIRED,
        policy=FitTierPolicy(),
    )

    assert tier is FitTier.REJECT
    assert reason is FitReasonCode.INELIGIBLE


def test_rank_fit_uses_frozen_weighted_formula_and_assigns_tier() -> None:
    assessment = FitAssessment(
        components=FitComponents(
            demonstrated_evidence=1.0,
            role_family_alignment=0.8,
            technical_overlap=0.8,
            level_compatibility=0.9,
            company_quality=0.7,
            location_authorization=1.0,
            career_goal_alignment=0.9,
            freshness=0.8,
        ),
        rationale=("Synthetic evidence-backed assessment",),
        candidate_fact_ids=("fact-1",),
        research_evidence_ids=("research-1",),
    )

    result = rank_fit(
        score_id="score-1",
        job_id="job-1",
        assessment=assessment,
        eligibility_outcome=EligibilityOutcome.ELIGIBLE,
        policy=FitTierPolicy(),
        scorer_version="deterministic-v1",
        scored_at=datetime(2026, 7, 22, tzinfo=UTC),
    )

    assert result.total == pytest.approx(0.875)
    assert result.tier is FitTier.B
    assert result.rationale[-1] == FitReasonCode.TIER_B.value


def test_assessment_rejects_a_model_supplied_tier() -> None:
    with pytest.raises(ValidationError):
        FitAssessment.model_validate(
            {
                "components": {
                    "demonstrated_evidence": 1.0,
                    "role_family_alignment": 1.0,
                    "technical_overlap": 1.0,
                    "level_compatibility": 1.0,
                    "company_quality": 1.0,
                    "location_authorization": 1.0,
                    "career_goal_alignment": 1.0,
                    "freshness": 1.0,
                },
                "rationale": [],
                "candidate_fact_ids": [],
                "research_evidence_ids": [],
                "tier": "A",
            }
        )


def test_provisional_tier_supports_post_research_sponsorship_decision() -> None:
    assessment = FitAssessment(
        components=FitComponents(
            demonstrated_evidence=0.85,
            role_family_alignment=0.85,
            technical_overlap=0.85,
            level_compatibility=0.85,
            company_quality=0.85,
            location_authorization=0.85,
            career_goal_alignment=0.85,
            freshness=0.85,
        ),
        rationale=("synthetic",),
        candidate_fact_ids=("fact-1",),
        research_evidence_ids=("research-1",),
    )

    assert provisional_tier(assessment, FitTierPolicy()) is FitTier.B
