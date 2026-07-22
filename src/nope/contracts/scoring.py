from __future__ import annotations

import math
from typing import ClassVar

from pydantic import AwareDatetime, model_validator

from nope.contracts.base import ContractModel, Score
from nope.contracts.enums import FitTier


class FitComponents(ContractModel):
    demonstrated_evidence: Score
    role_family_alignment: Score
    technical_overlap: Score
    level_compatibility: Score
    company_quality: Score
    location_authorization: Score
    career_goal_alignment: Score
    freshness: Score


class FitScore(ContractModel):
    WEIGHTS: ClassVar[dict[str, float]] = {
        "demonstrated_evidence": 0.20,
        "role_family_alignment": 0.15,
        "technical_overlap": 0.15,
        "level_compatibility": 0.15,
        "company_quality": 0.10,
        "location_authorization": 0.10,
        "career_goal_alignment": 0.10,
        "freshness": 0.05,
    }

    score_id: str
    job_id: str
    components: FitComponents
    total: Score
    tier: FitTier
    rationale: tuple[str, ...]
    candidate_fact_ids: tuple[str, ...]
    research_evidence_ids: tuple[str, ...]
    scorer_version: str
    scored_at: AwareDatetime

    @model_validator(mode="after")
    def total_matches_components(self) -> FitScore:
        weighted = sum(
            getattr(self.components, name) * weight for name, weight in self.WEIGHTS.items()
        )
        if not math.isclose(self.total, weighted, abs_tol=1e-6):
            raise ValueError(f"fit total {self.total} does not match weighted total {weighted}")
        return self
