from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.contracts.enums import ApplicationState
from nope.contracts.runtime import StateTransition
from nope.runtime.engine import RuntimeStateEngine
from nope.runtime.state_machine import InvalidTransitionError

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)


class MemoryLedger:
    def __init__(
        self,
        state: ApplicationState,
        *,
        has_receipt: bool = False,
        uncertain: bool = False,
    ) -> None:
        self.state = state
        self.receipt = has_receipt
        self.uncertain = uncertain
        self.transitions: list[StateTransition] = []

    def current_state(self, application_id: str) -> ApplicationState:
        assert application_id == "application-1"
        return self.state

    def append_transition(self, transition: StateTransition) -> None:
        self.transitions.append(transition)
        self.state = transition.to_state

    def has_submission_receipt(self, application_id: str) -> bool:
        assert application_id == "application-1"
        return self.receipt

    def has_uncertain_submission(self, application_id: str) -> bool:
        assert application_id == "application-1"
        return self.uncertain


def test_runtime_engine_validates_and_persists_one_edge() -> None:
    ledger = MemoryLedger(ApplicationState.DISCOVERED)
    engine = RuntimeStateEngine(ledger)

    transition = engine.transition(
        application_id="application-1",
        to_state=ApplicationState.PARSED,
        reason_code="JOB_PARSED",
        occurred_at=NOW,
        evidence_ids=("snapshot-1",),
    )

    assert transition.from_state is ApplicationState.DISCOVERED
    assert ledger.transitions == [transition]
    assert ledger.state is ApplicationState.PARSED


def test_runtime_engine_rejects_forbidden_edge_before_persistence() -> None:
    ledger = MemoryLedger(ApplicationState.DISCOVERED)
    engine = RuntimeStateEngine(ledger)

    with pytest.raises(InvalidTransitionError, match="forbidden"):
        engine.transition(
            application_id="application-1",
            to_state=ApplicationState.SUBMITTING,
            reason_code="BYPASS",
            occurred_at=NOW,
        )

    assert ledger.transitions == []


@pytest.mark.parametrize("receipt,uncertain", [(True, False), (False, True)])
def test_submission_reentry_is_denied_by_durable_evidence(
    receipt: bool,
    uncertain: bool,
) -> None:
    ledger = MemoryLedger(
        ApplicationState.POLICY_VALIDATED,
        has_receipt=receipt,
        uncertain=uncertain,
    )
    engine = RuntimeStateEngine(ledger)

    with pytest.raises(InvalidTransitionError, match="cannot re-enter"):
        engine.transition(
            application_id="application-1",
            to_state=ApplicationState.SUBMITTING,
            reason_code="SUBMISSION_INTENT",
            occurred_at=NOW,
        )

    assert ledger.transitions == []
