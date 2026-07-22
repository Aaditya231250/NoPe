from __future__ import annotations

from decimal import Decimal

from pydantic import AwareDatetime, Field, model_validator

from nope.contracts.base import ContractModel, NonNegativeInt, PositiveInt, Sha256
from nope.contracts.enums import ATSKind, ReleaseGateKind, ReleaseState


class ReleaseHashes(ContractModel):
    config_sha256: Sha256
    dossier_sha256: Sha256
    resume_sha256: Sha256
    prompts_sha256: Sha256
    code_contract_sha256: Sha256


class RunRelease(ContractModel):
    release_id: str
    version: int = Field(gt=0)
    state: ReleaseState
    hashes: ReleaseHashes
    release_sha256: Sha256
    frozen_at: AwareDatetime | None = None
    pilot_approved_at: AwareDatetime | None = None
    invalidated_at: AwareDatetime | None = None


class ReleaseGateRatio(ContractModel):
    metric_id: str
    numerator: NonNegativeInt
    denominator: PositiveInt

    @model_validator(mode="after")
    def numerator_does_not_exceed_denominator(self) -> ReleaseGateRatio:
        if self.numerator > self.denominator:
            raise ValueError("ratio numerator cannot exceed denominator")
        return self


class ReleaseGateMeasurement(ContractModel):
    measurement_id: str
    release_id: str
    gate: ReleaseGateKind
    sample_ids: tuple[str, ...]
    ats_sample_counts: dict[ATSKind, NonNegativeInt]
    scenario_labels: tuple[str, ...] = ()
    ratios: tuple[ReleaseGateRatio, ...]
    scalar_metrics: dict[str, Decimal] = Field(default_factory=dict)
    evaluator_version: str
    artifact_paths: tuple[str, ...]
    recorded_at: AwareDatetime

    @model_validator(mode="after")
    def validate_samples_and_metrics(self) -> ReleaseGateMeasurement:
        if not self.sample_ids or len(self.sample_ids) != len(set(self.sample_ids)):
            raise ValueError("release-gate sample IDs must be non-empty and unique")
        if sum(self.ats_sample_counts.values()) != len(self.sample_ids):
            raise ValueError("ATS sample counts must equal the sample ID count")
        metric_ids = tuple(metric.metric_id for metric in self.ratios)
        if len(metric_ids) != len(set(metric_ids)):
            raise ValueError("release-gate ratio metric IDs must be unique")
        if any(value < 0 for value in self.scalar_metrics.values()):
            raise ValueError("release-gate scalar metrics cannot be negative")
        return self


class ReleaseGateDecision(ContractModel):
    release_id: str
    measurement_id: str
    gate: ReleaseGateKind
    passed: bool
    reason_codes: tuple[str, ...]
    evaluator_version: str
    evaluated_at: AwareDatetime
