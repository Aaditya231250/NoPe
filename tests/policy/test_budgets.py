from __future__ import annotations

from decimal import Decimal

import pytest

from nope.contracts.enums import FitTier
from nope.policy.budgets import BudgetRequest, BudgetSnapshot, admit_budget
from nope.policy.models import PaidBudgetPolicy, TierBudgetPolicy
from nope.policy.reasons import BudgetReasonCode

pytestmark = pytest.mark.offline


@pytest.fixture
def budget_policy() -> PaidBudgetPolicy:
    return PaidBudgetPolicy(
        total_budget_usd=Decimal("40"),
        warning_usd=Decimal("28"),
        disable_deep_research_usd=Decimal("34"),
        hard_stop_usd=Decimal("40"),
        stage_budgets_usd={
            "company_research": Decimal("8"),
            "fit_scoring": Decimal("5"),
            "application_writing": Decimal("16"),
            "truth_and_voice_audits": Decimal("6"),
            "parsing_and_classification": Decimal("3"),
            "reserve": Decimal("2"),
        },
        tier_budgets={
            FitTier.A: TierBudgetPolicy(
                max_ai_cost_per_application_usd=Decimal("0.30"),
                deep_company_research=True,
                max_answer_rewrites=2,
            ),
            FitTier.B: TierBudgetPolicy(
                max_ai_cost_per_application_usd=Decimal("0.06"),
                deep_company_research=False,
                max_answer_rewrites=1,
            ),
            FitTier.C: TierBudgetPolicy(
                max_ai_cost_per_application_usd=Decimal("0.015"),
                deep_company_research=False,
                max_answer_rewrites=0,
            ),
        },
    )


def test_global_hard_stop_precedes_stage_and_tier_limits(
    budget_policy: PaidBudgetPolicy,
) -> None:
    result = admit_budget(
        BudgetRequest(
            application_id="application-1",
            stage="application_writing",
            tier=FitTier.C,
            estimated_cost_usd=Decimal("0.10"),
        ),
        BudgetSnapshot(
            total_spent_usd=Decimal("40"),
            stage_spent_usd={"application_writing": Decimal("16")},
            application_spent_usd={"application-1": Decimal("0.02")},
        ),
        budget_policy,
    )

    assert result.allowed is False
    assert result.reason_code is BudgetReasonCode.GLOBAL_HARD_STOP


def test_stage_limit_precedes_tier_limit(budget_policy: PaidBudgetPolicy) -> None:
    result = admit_budget(
        BudgetRequest(
            application_id="application-1",
            stage="fit_scoring",
            tier=FitTier.C,
            estimated_cost_usd=Decimal("0.10"),
        ),
        BudgetSnapshot(
            total_spent_usd=Decimal("10"),
            stage_spent_usd={"fit_scoring": Decimal("5")},
            application_spent_usd={"application-1": Decimal("0.02")},
        ),
        budget_policy,
    )

    assert result.reason_code is BudgetReasonCode.STAGE_BUDGET_EXCEEDED


def test_tier_per_application_limit_is_enforced(budget_policy: PaidBudgetPolicy) -> None:
    result = admit_budget(
        BudgetRequest(
            application_id="application-1",
            stage="application_writing",
            tier=FitTier.B,
            estimated_cost_usd=Decimal("0.02"),
        ),
        BudgetSnapshot(
            total_spent_usd=Decimal("10"),
            stage_spent_usd={"application_writing": Decimal("1")},
            application_spent_usd={"application-1": Decimal("0.05")},
        ),
        budget_policy,
    )

    assert result.reason_code is BudgetReasonCode.TIER_APPLICATION_BUDGET_EXCEEDED


def test_deep_research_is_disabled_at_threshold(budget_policy: PaidBudgetPolicy) -> None:
    result = admit_budget(
        BudgetRequest(
            application_id="application-1",
            stage="company_research",
            tier=FitTier.A,
            estimated_cost_usd=Decimal("0.10"),
        ),
        BudgetSnapshot(
            total_spent_usd=Decimal("33.90"),
            stage_spent_usd={"company_research": Decimal("1")},
        ),
        budget_policy,
    )

    assert result.allowed is True
    assert result.deep_research_allowed is False


def test_tier_b_never_receives_deep_company_research(
    budget_policy: PaidBudgetPolicy,
) -> None:
    result = admit_budget(
        BudgetRequest(
            application_id="application-1",
            stage="company_research",
            tier=FitTier.B,
            estimated_cost_usd=Decimal("0.05"),
        ),
        BudgetSnapshot(
            total_spent_usd=Decimal("1"),
            stage_spent_usd={"company_research": Decimal("1")},
        ),
        budget_policy,
    )

    assert result.allowed is True
    assert result.deep_research_allowed is False
