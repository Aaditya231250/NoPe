from __future__ import annotations

from pydantic import JsonValue

from nope.contracts.base import Score
from nope.contracts.enums import GuardrailClass, GuardrailReasonCode
from nope.contracts.writing import GroundedClaim
from nope.writing.models import WritingModel


class AuditFinding(WritingModel):
    guardrail_id: str
    guardrail_class: GuardrailClass
    reason_code: GuardrailReasonCode
    passed: bool
    observed_value: JsonValue
    required_value: JsonValue
    detail: str
    evidence_ids: tuple[str, ...] = ()


class ScoreAudit(WritingModel):
    score: Score
    finding: AuditFinding


class TruthAudit(WritingModel):
    score: Score
    valid_claims: tuple[GroundedClaim, ...]
    unsupported_claims: tuple[str, ...]
    unverified_ids: tuple[str, ...]
    findings: tuple[AuditFinding, ...]
