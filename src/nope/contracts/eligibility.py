from __future__ import annotations

from pydantic import AwareDatetime

from nope.contracts.base import Confidence, ContractModel, JsonPayload, Sha256
from nope.contracts.enums import EligibilityOutcome


class EligibilityReason(ContractModel):
    rule_id: str
    message: str
    observed_value: JsonPayload
    policy_value: JsonPayload
    evidence_ids: tuple[str, ...]
    confidence: Confidence
    hard: bool


class EligibilityDecision(ContractModel):
    decision_id: str
    job_id: str
    outcome: EligibilityOutcome
    reasons: tuple[EligibilityReason, ...]
    policy_sha256: Sha256
    decided_at: AwareDatetime

