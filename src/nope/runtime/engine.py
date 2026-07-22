from __future__ import annotations

from datetime import datetime

from nope.contracts.enums import ApplicationState
from nope.contracts.runtime import StateTransition
from nope.ports.repositories import ApplicationLedger
from nope.runtime.state_machine import InvalidTransitionError, make_transition


class RuntimeStateEngine:
    """The sole domain service that accepts and persists application edges."""

    def __init__(self, ledger: ApplicationLedger) -> None:
        self._ledger = ledger

    def transition(
        self,
        *,
        application_id: str,
        to_state: ApplicationState,
        reason_code: str,
        occurred_at: datetime,
        evidence_ids: tuple[str, ...] = (),
    ) -> StateTransition:
        from_state = self._ledger.current_state(application_id)
        if to_state is ApplicationState.SUBMITTING:
            if self._ledger.has_submission_receipt(application_id):
                raise InvalidTransitionError(
                    "an application with a receipt cannot re-enter submission"
                )
            if self._ledger.has_uncertain_submission(application_id):
                raise InvalidTransitionError(
                    "an uncertain application cannot re-enter submission"
                )
        transition = make_transition(
            application_id=application_id,
            from_state=from_state,
            to_state=to_state,
            reason_code=reason_code,
            occurred_at=occurred_at,
            evidence_ids=evidence_ids,
        )
        self._ledger.append_transition(transition)
        return transition
