from __future__ import annotations

from typing import Protocol

from nope.contracts.enums import ApplicationState
from nope.contracts.runtime import StateTransition


class ApplicationLedger(Protocol):
    def current_state(self, application_id: str) -> ApplicationState: ...

    def append_transition(self, transition: StateTransition) -> None: ...

    def has_submission_receipt(self, application_id: str) -> bool: ...

    def has_uncertain_submission(self, application_id: str) -> bool: ...
