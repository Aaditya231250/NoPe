from __future__ import annotations

from datetime import UTC, datetime
from itertools import pairwise

import pytest

from nope.contracts.enums import ApplicationState
from nope.runtime.state_machine import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATES,
    InvalidTransitionError,
    can_transition,
    make_transition,
)

pytestmark = pytest.mark.offline


def test_two_phase_happy_path_is_explicit() -> None:
    path = (
        ApplicationState.DISCOVERED,
        ApplicationState.PARSED,
        ApplicationState.FILTERED,
        ApplicationState.RESEARCHED,
        ApplicationState.SCORED,
        ApplicationState.WRITING_READY,
        ApplicationState.FORM_OPENED,
        ApplicationState.FORM_MAPPED,
        ApplicationState.ANSWERS_PREPARED,
        ApplicationState.PACKAGE_FROZEN,
        ApplicationState.SUBMISSION_FORM_OPENED,
        ApplicationState.FORM_REVALIDATED,
        ApplicationState.FORM_FILLED,
        ApplicationState.POLICY_VALIDATED,
        ApplicationState.SUBMITTING,
        ApplicationState.SUBMITTED,
        ApplicationState.CONFIRMATION_CAPTURED,
    )

    assert all(can_transition(left, right) for left, right in pairwise(path))


def test_terminal_states_have_no_outgoing_transition() -> None:
    assert all(state not in ALLOWED_TRANSITIONS for state in TERMINAL_STATES)
    assert not can_transition(
        ApplicationState.SUBMISSION_UNCERTAIN,
        ApplicationState.SUBMITTING,
    )


def test_forbidden_shortcut_is_rejected() -> None:
    with pytest.raises(InvalidTransitionError, match="forbidden"):
        make_transition(
            application_id="application-1",
            from_state=ApplicationState.PACKAGE_FROZEN,
            to_state=ApplicationState.SUBMITTING,
            reason_code="attempted_shortcut",
            occurred_at=datetime(2026, 7, 22, tzinfo=UTC),
        )
