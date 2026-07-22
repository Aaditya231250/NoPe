from __future__ import annotations

from decimal import Decimal

import pytest

from nope.ats import AshbyAdapter, GenericAdapter
from nope.ats.models import ObservedField, SubmissionClickObservation
from nope.browser import (
    BrowserManager,
    BrowserSafetyError,
    FrozenSubmissionPermit,
    InMemoryBrowserFailureSink,
    InMemoryFrozenPackageStore,
    PlaywrightSubmissionGateway,
)
from nope.contracts.enums import (
    ATSKind,
    FitTier,
    GuardrailReasonCode,
    SchedulerAction,
    SubmissionOutcome,
)
from nope.contracts.gateway import FillFormRequest
from nope.contracts.runtime import CampaignHealth
from nope.cost.ledger import AtomicCostLedger, CostReservation
from nope.policy.models import PaidBudgetPolicy, TierBudgetPolicy
from nope.runtime.scheduler import evaluate_campaign_health

from .helpers import (
    FakeSession,
    FakeSessionFactory,
    FixedClock,
    h,
    open_request,
    plan_for,
    snapshot,
    submission_command,
)

pytestmark = pytest.mark.offline


def manager_for(
    session: FakeSession,
    plan: object,
) -> tuple[BrowserManager, InMemoryBrowserFailureSink]:
    from nope.ats.models import FrozenFillPlan

    assert isinstance(plan, FrozenFillPlan)
    sink = InMemoryBrowserFailureSink()
    return (
        BrowserManager(
            session_factory=FakeSessionFactory(session),
            package_store=InMemoryFrozenPackageStore((plan,)),
            failure_sink=sink,
            clock=FixedClock(),
            policy_sha256=h("policy"),
        ),
        sink,
    )


@pytest.mark.asyncio
async def test_package_and_form_hash_drift_both_halt_before_first_write() -> None:
    observed = snapshot(ATSKind.ASHBY)
    plan = plan_for(AshbyAdapter(), observed)
    tampered = plan.model_copy(
        update={
            "package": plan.package.model_copy(
                update={"selected_answer_ids": ("not-frozen",)}
            )
        }
    )
    with pytest.raises(ValueError, match="self-hash"):
        InMemoryFrozenPackageStore((tampered,))

    session = FakeSession((observed,))
    manager, _ = manager_for(session, plan)
    opened = open_request(ats_kind=ATSKind.ASHBY, read_only=False)
    await manager.open_form(opened)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=opened.browser_run_id,
                application_id=opened.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=h("different-form"),
            )
        )

    assert caught.value.code == "PACKAGE_FORM_DRIFT"
    assert session.writes == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "expected_sensitive"),
    (
        (
            ObservedField(
                stable_key="work_authorization",
                locator_key="#authorization",
                label="Are you legally authorized to work in this country?",
                kind="radio",
                required=True,
            ),
            True,
        ),
        (
            ObservedField(
                stable_key="legal_attestation",
                locator_key="#attestation",
                label="Attest that every statement is legally accurate",
                kind="checkbox",
                required=True,
            ),
            False,
        ),
    ),
)
async def test_new_sensitive_or_legal_question_is_retained_exactly_without_guessing(
    field: ObservedField,
    expected_sensitive: bool,
) -> None:
    initial = snapshot(ATSKind.ASHBY)
    plan = plan_for(AshbyAdapter(), initial)
    changed = initial.model_copy(update={"fields": (*initial.fields, field)})
    session = FakeSession((changed,))
    manager, sink = manager_for(session, plan)
    opened = open_request(ats_kind=ATSKind.ASHBY, read_only=False)
    await manager.open_form(opened)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=opened.browser_run_id,
                application_id=opened.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )

    assert caught.value.code == "REQUIRED_FIELD_UNKNOWN"
    assert session.writes == []
    retained = sink.responses[-1]
    assert retained.sensitive is expected_sensitive
    assert retained.value == {
        "status": "not_prepared",
        "label": field.label,
        "stable_key": field.stable_key,
        "options": [],
    }
    assert sink.questions[-1].label == field.label
    assert sink.evaluations[-1].subject_id == retained.response_id
    assert sink.evaluations[-1].reason_code is GuardrailReasonCode.REQUIRED_FIELD_UNKNOWN


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "adapter", "observed", "expected_code"),
    (
        (
            ATSKind.GENERIC,
            GenericAdapter(),
            snapshot(ATSKind.GENERIC),
            "GENERIC_ATS_SUBMIT_FORBIDDEN",
        ),
        (
            ATSKind.ASHBY,
            AshbyAdapter(),
            snapshot(ATSKind.ASHBY, page_text="Verify you are human"),
            "CAPTCHA_DETECTED",
        ),
        (
            ATSKind.ASHBY,
            AshbyAdapter(),
            snapshot(ATSKind.ASHBY, page_text="Sign in to apply"),
            "LOGIN_REQUIRED",
        ),
        (
            ATSKind.ASHBY,
            AshbyAdapter(),
            snapshot(
                ATSKind.ASHBY,
                fields=(
                    ObservedField(
                        stable_key="email",
                        locator_key="#hidden-email",
                        label="Email",
                        kind="email",
                        required=True,
                        visible=False,
                    ),
                ),
            ),
            "INVISIBLE_REQUIRED_FIELD",
        ),
    ),
)
async def test_unsupported_or_blocked_forms_never_receive_a_write(
    kind: ATSKind,
    adapter: object,
    observed: object,
    expected_code: str,
) -> None:
    from nope.ats.base import ATSAdapter
    from nope.ats.models import FormSnapshot

    assert isinstance(adapter, ATSAdapter)
    assert isinstance(observed, FormSnapshot)
    plan = plan_for(adapter, observed)
    session = FakeSession((observed,))
    manager, _ = manager_for(session, plan)
    opened = open_request(ats_kind=kind, read_only=False)
    await manager.open_form(opened)

    with pytest.raises(BrowserSafetyError) as caught:
        await manager.fill_form(
            FillFormRequest(
                browser_run_id=opened.browser_run_id,
                application_id=opened.application_id,
                package_sha256=plan.package.package_sha256,
                expected_form_signature=plan.package.inspected_form_signature,
            )
        )

    assert caught.value.code == expected_code
    assert session.writes == []


class UncertainTransport:
    def __init__(self) -> None:
        self.call_count = 0

    async def click_submit(self) -> SubmissionClickObservation:
        self.call_count += 1
        return SubmissionClickObservation(
            click_started=True,
            response_status=502,
            diagnostic="connection lost after submit click",
        )


@pytest.mark.asyncio
async def test_uncertain_submission_is_terminal_replay_safe_and_stops_scheduler() -> None:
    transport = UncertainTransport()
    gateway = PlaywrightSubmissionGateway(
        permit=FrozenSubmissionPermit(
            application_id="application-1",
            idempotency_key=h("idempotency"),
            release_sha256=h("release"),
            resume_sha256=h("resume"),
            form_signature=h("form"),
            ats_kind=ATSKind.ASHBY,
            policy_validated=True,
            all_required_fields_valid=True,
        ),
        transport=transport,
        clock=FixedClock(),
    )
    command = submission_command()

    first = await gateway.submit(command)
    replay = await gateway.submit(command)
    with pytest.raises(BrowserSafetyError) as caught:
        await gateway.submit(
            submission_command(attempt_id="different-attempt")
        )

    assert first == replay
    assert first.outcome is SubmissionOutcome.UNCERTAIN
    assert caught.value.code == "DUPLICATE_RISK_DETECTED"
    assert transport.call_count == 1
    decision = evaluate_campaign_health(
        CampaignHealth(
            sample_size=1,
            browser_failure_rate=0,
            changed_form_rate=0,
            submission_uncertain_count=1,
            duplicate_risk_detected=False,
            incorrect_sensitive_answer_detected=False,
            release_hash_drift_detected=False,
            paid_budget_hard_stop_reached=False,
        ),
        active_browser_workers=4,
        active_submission_workers=4,
    )
    assert decision.action is SchedulerAction.STOP_CAMPAIGN
    assert "SUBMISSION_UNCERTAIN" in decision.reason_codes


def test_atomic_budget_denial_propagates_to_campaign_hard_stop() -> None:
    tiers = {
        tier: TierBudgetPolicy(
            max_ai_cost_per_application_usd=Decimal("1"),
            deep_company_research=False,
            max_answer_rewrites=0,
        )
        for tier in (FitTier.A, FitTier.B, FitTier.C)
    }
    ledger = AtomicCostLedger(
        PaidBudgetPolicy(
            total_budget_usd=Decimal("1"),
            warning_usd=Decimal("0.5"),
            disable_deep_research_usd=Decimal("0.8"),
            hard_stop_usd=Decimal("1"),
            stage_budgets_usd={"writing": Decimal("1")},
            tier_budgets=tiers,
        )
    )
    admitted = ledger.reserve(
        CostReservation(
            reservation_id="fills-budget",
            application_id="application-1",
            stage="writing",
            tier=FitTier.A,
            projected_cost_usd=Decimal("1"),
        )
    )
    denied = ledger.reserve(
        CostReservation(
            reservation_id="must-not-call-provider",
            application_id="application-2",
            stage="writing",
            tier=FitTier.A,
            projected_cost_usd=Decimal("0.01"),
        )
    )
    assert admitted.allowed is True
    assert denied.allowed is False
    assert ledger.projected_snapshot().total_spent_usd == Decimal("1")

    decision = evaluate_campaign_health(
        CampaignHealth(
            sample_size=1,
            browser_failure_rate=0,
            changed_form_rate=0,
            submission_uncertain_count=0,
            duplicate_risk_detected=False,
            incorrect_sensitive_answer_detected=False,
            release_hash_drift_detected=False,
            paid_budget_hard_stop_reached=True,
        ),
        active_browser_workers=2,
        active_submission_workers=2,
    )
    assert decision.action is SchedulerAction.STOP_CAMPAIGN
    assert "PAID_BUDGET_HARD_STOP" in decision.reason_codes
