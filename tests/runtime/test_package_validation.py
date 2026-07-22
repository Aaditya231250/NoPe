from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from nope.contracts.forms import PreparedApplicationPackage
from nope.runtime.package_freezer import freeze_application_package
from nope.runtime.package_validation import (
    PackageRevalidationObservation,
    PackageValidationReason,
    validate_reopened_package,
)

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, tzinfo=UTC)
SHA = "e" * 64


def package() -> PreparedApplicationPackage:
    return freeze_application_package(
        package_id="package-1",
        application_id="application-1",
        job_id="job-1",
        release_sha256=SHA,
        resume_sha256=SHA,
        policy_sha256=SHA,
        evidence_bundle_sha256=SHA,
        inspected_form_signature=SHA,
        question_ids=("name", "sponsorship"),
        selected_answer_ids=("answer-name", "answer-sponsorship"),
        prepared_at=NOW,
        expires_at=NOW + timedelta(hours=1),
    )


def observation(**updates: object) -> PackageRevalidationObservation:
    values: dict[str, object] = {
        "package": package(),
        "current_release_sha256": SHA,
        "current_resume_sha256": SHA,
        "current_policy_sha256": SHA,
        "reopened_form_signature": SHA,
        "reopened_required_question_ids": ("name", "sponsorship"),
        "role_active": True,
        "checked_at": NOW + timedelta(minutes=5),
    }
    values.update(updates)
    return PackageRevalidationObservation.model_validate(values)


def test_unchanged_frozen_package_is_valid() -> None:
    decision = validate_reopened_package(observation())
    assert decision.valid
    assert decision.reason is PackageValidationReason.VALID


def test_tampered_package_hash_fails_before_other_revalidation() -> None:
    tampered = package().model_copy(update={"job_id": "tampered-job"})
    decision = validate_reopened_package(
        observation(package=tampered, role_active=False)
    )

    assert not decision.valid
    assert decision.reason is PackageValidationReason.PACKAGE_HASH_INVALID


@pytest.mark.parametrize(
    ("update", "reason"),
    (
        ({"role_active": False}, PackageValidationReason.JOB_INACTIVE),
        (
            {"checked_at": NOW + timedelta(hours=1)},
            PackageValidationReason.PACKAGE_EXPIRED,
        ),
        ({"current_release_sha256": "a" * 64}, PackageValidationReason.RELEASE_HASH_DRIFT),
        ({"current_resume_sha256": "a" * 64}, PackageValidationReason.RESUME_HASH_DRIFT),
        ({"current_policy_sha256": "a" * 64}, PackageValidationReason.POLICY_HASH_DRIFT),
        ({"reopened_form_signature": "a" * 64}, PackageValidationReason.FORM_SIGNATURE_CHANGED),
        (
            {"reopened_required_question_ids": ("name", "new-required")},
            PackageValidationReason.REQUIRED_QUESTION_CHANGED,
        ),
    ),
)
def test_any_drift_fails_closed(
    update: dict[str, object],
    reason: PackageValidationReason,
) -> None:
    decision = validate_reopened_package(observation(**update))
    assert not decision.valid
    assert decision.reason is reason
