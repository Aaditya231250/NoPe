from __future__ import annotations

from decimal import Decimal

from pydantic import Field

from nope.contracts.base import ContractModel
from nope.contracts.enums import FitTier
from nope.policy.models import PaidBudgetPolicy
from nope.policy.reasons import BudgetReasonCode


class BudgetSnapshot(ContractModel):
    total_spent_usd: Decimal = Field(ge=0)
    stage_spent_usd: dict[str, Decimal]
    application_spent_usd: dict[str, Decimal] = Field(default_factory=dict)


class BudgetRequest(ContractModel):
    application_id: str
    stage: str
    tier: FitTier
    estimated_cost_usd: Decimal = Field(ge=0)


class BudgetAdmission(ContractModel):
    allowed: bool
    reason_code: BudgetReasonCode
    projected_total_usd: Decimal
    projected_stage_usd: Decimal
    projected_application_usd: Decimal
    warning_reached: bool
    deep_research_allowed: bool


def admit_budget(
    request: BudgetRequest,
    snapshot: BudgetSnapshot,
    policy: PaidBudgetPolicy,
) -> BudgetAdmission:
    """Apply fail-closed budget precedence: global, stage, then tier.

    This ordering is deliberate. If several limits are exhausted, the global
    hard stop is always the reported blocker and no narrower allowance can
    override it.
    """

    projected_total = snapshot.total_spent_usd + request.estimated_cost_usd
    current_stage = snapshot.stage_spent_usd.get(request.stage, Decimal("0"))
    projected_stage = current_stage + request.estimated_cost_usd
    current_application = snapshot.application_spent_usd.get(request.application_id, Decimal("0"))
    projected_application = current_application + request.estimated_cost_usd
    warning_reached = projected_total >= policy.warning_usd
    deep_research_allowed = projected_total < policy.disable_deep_research_usd

    def decision(allowed: bool, reason: BudgetReasonCode) -> BudgetAdmission:
        return BudgetAdmission(
            allowed=allowed,
            reason_code=reason,
            projected_total_usd=projected_total,
            projected_stage_usd=projected_stage,
            projected_application_usd=projected_application,
            warning_reached=warning_reached,
            deep_research_allowed=deep_research_allowed and allowed,
        )

    if snapshot.total_spent_usd >= policy.hard_stop_usd or (projected_total > policy.hard_stop_usd):
        return decision(False, BudgetReasonCode.GLOBAL_HARD_STOP)

    stage_limit = policy.stage_budgets_usd.get(request.stage)
    if stage_limit is None:
        return decision(False, BudgetReasonCode.STAGE_NOT_CONFIGURED)
    if projected_stage > stage_limit:
        return decision(False, BudgetReasonCode.STAGE_BUDGET_EXCEEDED)

    tier_limit = policy.tier_budgets.get(request.tier)
    if tier_limit is None:
        return decision(False, BudgetReasonCode.TIER_NOT_CONFIGURED)
    if projected_application > tier_limit.max_ai_cost_per_application_usd:
        return decision(False, BudgetReasonCode.TIER_APPLICATION_BUDGET_EXCEEDED)

    tier_allows_research = tier_limit.deep_company_research
    result = decision(True, BudgetReasonCode.ALLOWED)
    return result.model_copy(
        update={"deep_research_allowed": result.deep_research_allowed and tier_allows_research}
    )
