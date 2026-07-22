from __future__ import annotations

from nope.contracts.base import Sha256
from nope.runtime.hashing import sha256_contract


def application_idempotency_key(job_fingerprint: Sha256) -> Sha256:
    """Return the stable one-operational-application key for a canonical job."""

    return sha256_contract(
        {
            "namespace": "nope.application.v1",
            "job_fingerprint": job_fingerprint,
        }
    )


def submission_idempotency_key(application_id: str) -> Sha256:
    """Return a key that cannot change when a package, form, or attempt is recreated."""

    if not application_id.strip():
        raise ValueError("application ID cannot be empty")
    return sha256_contract(
        {
            "namespace": "nope.submission.v1",
            "application_id": application_id,
        }
    )
