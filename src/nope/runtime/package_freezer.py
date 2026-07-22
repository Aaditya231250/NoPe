from __future__ import annotations

from datetime import datetime

from nope.contracts.base import Sha256
from nope.contracts.forms import PreparedApplicationPackage
from nope.runtime.hashing import sha256_contract


def package_content_sha256(package: PreparedApplicationPackage) -> Sha256:
    """Hash every frozen package field except the self-identifying hash."""

    return sha256_contract(package.model_dump(mode="python", exclude={"package_sha256"}))


def package_hash_matches(package: PreparedApplicationPackage) -> bool:
    return package.package_sha256 == package_content_sha256(package)


def freeze_application_package(
    *,
    package_id: str,
    application_id: str,
    job_id: str,
    release_sha256: Sha256,
    resume_sha256: Sha256,
    policy_sha256: Sha256,
    evidence_bundle_sha256: Sha256,
    inspected_form_signature: Sha256,
    question_ids: tuple[str, ...],
    selected_answer_ids: tuple[str, ...],
    prepared_at: datetime,
    expires_at: datetime,
) -> PreparedApplicationPackage:
    draft = PreparedApplicationPackage(
        package_id=package_id,
        application_id=application_id,
        job_id=job_id,
        release_sha256=release_sha256,
        resume_sha256=resume_sha256,
        policy_sha256=policy_sha256,
        evidence_bundle_sha256=evidence_bundle_sha256,
        inspected_form_signature=inspected_form_signature,
        question_ids=question_ids,
        selected_answer_ids=selected_answer_ids,
        package_sha256="0" * 64,
        prepared_at=prepared_at,
        expires_at=expires_at,
    )
    return draft.model_copy(update={"package_sha256": package_content_sha256(draft)})
