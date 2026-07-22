from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from nope.contracts.forms import PreparedApplicationPackage
from nope.runtime.package_freezer import (
    freeze_application_package,
    package_content_sha256,
    package_hash_matches,
)

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64


def package() -> PreparedApplicationPackage:
    return freeze_application_package(
        package_id="package-1",
        application_id="application-1",
        job_id="job-1",
        release_sha256=SHA_A,
        resume_sha256=SHA_B,
        policy_sha256=SHA_C,
        evidence_bundle_sha256=SHA_A,
        inspected_form_signature=SHA_B,
        question_ids=("question-1", "question-2"),
        selected_answer_ids=("answer-1", "answer-2"),
        prepared_at=NOW,
        expires_at=NOW + timedelta(hours=1),
    )


def test_package_hash_is_deterministic_and_self_verifying() -> None:
    first = package()
    second = package()

    assert first == second
    assert package_hash_matches(first)
    assert first.package_sha256 == package_content_sha256(first)


def test_any_frozen_field_drift_invalidates_package_hash() -> None:
    frozen = package()
    changed = frozen.model_copy(update={"question_ids": ("question-1", "new-question")})

    assert not package_hash_matches(changed)
