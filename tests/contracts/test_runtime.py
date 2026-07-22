from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from nope.contracts.enums import RuntimeMode, SubmissionOutcome
from nope.contracts.runtime import RuntimeCapabilities, SubmissionResult

pytestmark = pytest.mark.offline


def test_offline_mode_cannot_receive_side_effect_capabilities() -> None:
    with pytest.raises(ValidationError, match="cannot grant external side effects"):
        RuntimeCapabilities(
            run_id="run-1",
            mode=RuntimeMode.OFFLINE_FIXTURE,
            release_id=None,
            external_network_allowed=True,
            paid_ai_allowed=False,
            submission_allowed=False,
            attended=False,
        )


def test_pilot_must_be_attended() -> None:
    with pytest.raises(ValidationError, match="must be attended"):
        RuntimeCapabilities(
            run_id="run-1",
            mode=RuntimeMode.PILOT,
            release_id="release-1",
            external_network_allowed=True,
            paid_ai_allowed=False,
            submission_allowed=True,
            attended=False,
        )


def test_confirmed_submission_requires_evidence() -> None:
    with pytest.raises(ValidationError, match="requires confirmation evidence"):
        SubmissionResult(
            application_id="application-1",
            attempt_id="attempt-1",
            outcome=SubmissionOutcome.CONFIRMED,
            side_effect_may_have_occurred=True,
            provider_submission_id=None,
            response_fingerprint=None,
            completed_at=datetime(2026, 7, 22, tzinfo=UTC),
            diagnostic=None,
        )


def test_uncertain_submission_must_acknowledge_possible_side_effect() -> None:
    with pytest.raises(ValidationError, match="requires possible side effect"):
        SubmissionResult(
            application_id="application-1",
            attempt_id="attempt-1",
            outcome=SubmissionOutcome.UNCERTAIN,
            side_effect_may_have_occurred=False,
            provider_submission_id=None,
            response_fingerprint=None,
            completed_at=datetime(2026, 7, 22, tzinfo=UTC),
            diagnostic="connection lost after click",
        )
