from __future__ import annotations

import pytest

from nope.runtime.idempotency import application_idempotency_key, submission_idempotency_key

pytestmark = pytest.mark.offline


def test_application_key_is_stable_and_job_specific() -> None:
    first_job = "a" * 64
    second_job = "b" * 64

    assert application_idempotency_key(first_job) == application_idempotency_key(first_job)
    assert application_idempotency_key(first_job) != application_idempotency_key(second_job)


def test_submission_key_is_stable_across_attempt_reconstruction() -> None:
    first = submission_idempotency_key("application-1")
    reconstructed = submission_idempotency_key("application-1")

    assert first == reconstructed
    assert len(first) == 64


def test_submission_key_differs_by_application() -> None:
    assert submission_idempotency_key("application-1") != submission_idempotency_key(
        "application-2"
    )


def test_empty_application_id_fails_closed() -> None:
    with pytest.raises(ValueError, match="cannot be empty"):
        submission_idempotency_key("   ")
