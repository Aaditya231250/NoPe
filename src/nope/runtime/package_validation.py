from __future__ import annotations

from enum import StrEnum

from pydantic import AwareDatetime

from nope.contracts.base import ContractModel, Sha256
from nope.contracts.forms import PreparedApplicationPackage
from nope.runtime.package_freezer import package_hash_matches


class PackageValidationReason(StrEnum):
    VALID = "VALID"
    PACKAGE_HASH_INVALID = "PACKAGE_HASH_INVALID"
    JOB_INACTIVE = "JOB_INACTIVE"
    PACKAGE_EXPIRED = "PACKAGE_EXPIRED"
    RELEASE_HASH_DRIFT = "RELEASE_HASH_DRIFT"
    RESUME_HASH_DRIFT = "RESUME_HASH_DRIFT"
    POLICY_HASH_DRIFT = "POLICY_HASH_DRIFT"
    FORM_SIGNATURE_CHANGED = "FORM_SIGNATURE_CHANGED"
    REQUIRED_QUESTION_CHANGED = "REQUIRED_QUESTION_CHANGED"


class PackageRevalidationObservation(ContractModel):
    package: PreparedApplicationPackage
    current_release_sha256: Sha256
    current_resume_sha256: Sha256
    current_policy_sha256: Sha256
    reopened_form_signature: Sha256
    reopened_required_question_ids: tuple[str, ...]
    role_active: bool
    checked_at: AwareDatetime


class PackageValidationDecision(ContractModel):
    valid: bool
    reason: PackageValidationReason


def validate_reopened_package(
    observation: PackageRevalidationObservation,
) -> PackageValidationDecision:
    """Revalidate a frozen package without invoking research, writing, or a model."""

    package = observation.package
    if not package_hash_matches(package):
        return _invalid(PackageValidationReason.PACKAGE_HASH_INVALID)
    if not observation.role_active:
        return _invalid(PackageValidationReason.JOB_INACTIVE)
    if observation.checked_at >= package.expires_at:
        return _invalid(PackageValidationReason.PACKAGE_EXPIRED)
    if observation.current_release_sha256 != package.release_sha256:
        return _invalid(PackageValidationReason.RELEASE_HASH_DRIFT)
    if observation.current_resume_sha256 != package.resume_sha256:
        return _invalid(PackageValidationReason.RESUME_HASH_DRIFT)
    if observation.current_policy_sha256 != package.policy_sha256:
        return _invalid(PackageValidationReason.POLICY_HASH_DRIFT)
    if observation.reopened_form_signature != package.inspected_form_signature:
        return _invalid(PackageValidationReason.FORM_SIGNATURE_CHANGED)
    if not set(observation.reopened_required_question_ids).issubset(package.question_ids):
        return _invalid(PackageValidationReason.REQUIRED_QUESTION_CHANGED)
    return PackageValidationDecision(valid=True, reason=PackageValidationReason.VALID)


def _invalid(reason: PackageValidationReason) -> PackageValidationDecision:
    return PackageValidationDecision(valid=False, reason=reason)
