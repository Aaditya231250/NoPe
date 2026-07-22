from __future__ import annotations

from nope.contracts.enums import ReleaseState


class InvalidReleaseTransitionError(ValueError):
    """Raised when a release attempts to bypass its real-world gates."""


RELEASE_TERMINAL_STATES = frozenset({ReleaseState.INVALIDATED, ReleaseState.RETIRED})

ALLOWED_RELEASE_TRANSITIONS: dict[ReleaseState, frozenset[ReleaseState]] = {
    ReleaseState.DRAFT: frozenset({ReleaseState.POLICY_FROZEN}),
    ReleaseState.POLICY_FROZEN: frozenset(
        {ReleaseState.PILOT_IN_PROGRESS, ReleaseState.INVALIDATED}
    ),
    ReleaseState.PILOT_IN_PROGRESS: frozenset(
        {ReleaseState.PILOT_APPROVED, ReleaseState.INVALIDATED}
    ),
    ReleaseState.PILOT_APPROVED: frozenset(
        {ReleaseState.INVALIDATED, ReleaseState.RETIRED}
    ),
}


def can_transition_release(from_state: ReleaseState, to_state: ReleaseState) -> bool:
    if from_state in RELEASE_TERMINAL_STATES:
        return False
    return to_state in ALLOWED_RELEASE_TRANSITIONS.get(from_state, frozenset())


def require_release_transition(from_state: ReleaseState, to_state: ReleaseState) -> None:
    if not can_transition_release(from_state, to_state):
        detail = f"release transition {from_state.value} -> {to_state.value} is forbidden"
        raise InvalidReleaseTransitionError(detail)
