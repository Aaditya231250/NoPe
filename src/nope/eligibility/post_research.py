from __future__ import annotations

from datetime import datetime
from typing import cast

from nope.contracts.base import JsonPayload
from nope.contracts.eligibility import EligibilityDecision, EligibilityReason
from nope.contracts.enums import EligibilityOutcome, FitTier
from nope.policy.models import AuthorizationPolicy
from nope.policy.reasons import EligibilityReasonCode
from nope.runtime.hashing import sha256_contract


def resolve_sponsorship_after_research(
    *,
    decision: EligibilityDecision,
    research_exhausted: bool,
    provisional_fit_tier: FitTier,
    authorization_policy: AuthorizationPolicy,
    decided_at: datetime,
) -> EligibilityDecision:
    """Resolve only the explicit A/B sponsorship-unknown exception after bounded research."""

    if decision.outcome is not EligibilityOutcome.RESEARCH_REQUIRED or not research_exhausted:
        return decision

    sponsorship_unknown = EligibilityReasonCode.SPONSORSHIP_UNKNOWN.value
    unresolved_codes = {reason.rule_id for reason in decision.reasons}
    if unresolved_codes != {sponsorship_unknown}:
        return decision

    allowed_tiers = authorization_policy.sponsorship_unknown_allowed_tiers
    allowed = (
        authorization_policy.allow_apply_when_sponsorship_unknown
        and provisional_fit_tier in allowed_tiers
    )
    outcome = EligibilityOutcome.ELIGIBLE if allowed else EligibilityOutcome.REJECT_LOW_VALUE
    resolution_code = (
        EligibilityReasonCode.SPONSORSHIP_UNKNOWN_ALLOWED_BY_TIER
        if allowed
        else EligibilityReasonCode.SPONSORSHIP_UNKNOWN_TIER_TOO_LOW
    )
    source_reason = decision.reasons[0]
    resolution = EligibilityReason(
        rule_id=resolution_code.value,
        message=(
            "Bounded research could not resolve sponsorship; frozen policy permits this fit tier."
            if allowed
            else "Bounded research could not resolve sponsorship and the fit tier is not permitted."
        ),
        observed_value=provisional_fit_tier.value,
        policy_value=cast(JsonPayload, sorted(tier.value for tier in allowed_tiers)),
        evidence_ids=source_reason.evidence_ids,
        confidence=source_reason.confidence,
        hard=False,
    )
    reasons = (*decision.reasons, resolution)
    decision_id = sha256_contract(
        {
            "job_id": decision.job_id,
            "outcome": outcome.value,
            "policy_sha256": decision.policy_sha256,
            "reasons": [reason.model_dump(mode="json") for reason in reasons],
        }
    )
    return EligibilityDecision(
        decision_id=decision_id,
        job_id=decision.job_id,
        outcome=outcome,
        reasons=reasons,
        policy_sha256=decision.policy_sha256,
        decided_at=decided_at,
    )
