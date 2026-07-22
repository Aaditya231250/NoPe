from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from nope.contracts.enums import FitTier
from nope.contracts.scoring import FitComponents, FitScore

pytestmark = pytest.mark.offline


def make_score(total: float) -> FitScore:
    components = FitComponents(
        demonstrated_evidence=0.8,
        role_family_alignment=0.8,
        technical_overlap=0.8,
        level_compatibility=0.8,
        company_quality=0.8,
        location_authorization=0.8,
        career_goal_alignment=0.8,
        freshness=0.8,
    )
    return FitScore(
        score_id="score-1",
        job_id="job-1",
        components=components,
        total=total,
        tier=FitTier.A,
        rationale=("verified evidence aligns",),
        candidate_fact_ids=("fact-1",),
        research_evidence_ids=("evidence-1",),
        scorer_version="gate1",
        scored_at=datetime(2026, 7, 22, tzinfo=UTC),
    )


def test_weighted_total_is_validated() -> None:
    assert make_score(0.8).total == 0.8


def test_mismatched_total_is_rejected() -> None:
    with pytest.raises(ValidationError, match="does not match weighted total"):
        make_score(0.7)

