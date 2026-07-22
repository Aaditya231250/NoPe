from __future__ import annotations

import pytest

from nope.contracts.enums import ReleaseState
from nope.runtime.release_state import (
    InvalidReleaseTransitionError,
    can_transition_release,
    require_release_transition,
)

pytestmark = pytest.mark.offline


def test_release_must_pass_through_pilot() -> None:
    assert can_transition_release(ReleaseState.DRAFT, ReleaseState.POLICY_FROZEN)
    assert can_transition_release(ReleaseState.POLICY_FROZEN, ReleaseState.PILOT_IN_PROGRESS)
    assert can_transition_release(ReleaseState.PILOT_IN_PROGRESS, ReleaseState.PILOT_APPROVED)


def test_draft_cannot_jump_to_live_approved() -> None:
    with pytest.raises(InvalidReleaseTransitionError, match="forbidden"):
        require_release_transition(ReleaseState.DRAFT, ReleaseState.PILOT_APPROVED)


@pytest.mark.parametrize("terminal", [ReleaseState.INVALIDATED, ReleaseState.RETIRED])
def test_terminal_release_cannot_be_reactivated(terminal: ReleaseState) -> None:
    assert not can_transition_release(terminal, ReleaseState.DRAFT)


def test_approved_release_can_be_invalidated_on_hash_drift() -> None:
    assert can_transition_release(ReleaseState.PILOT_APPROVED, ReleaseState.INVALIDATED)
