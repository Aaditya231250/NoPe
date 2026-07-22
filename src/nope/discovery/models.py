from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Self

from pydantic import AwareDatetime, model_validator

from nope.contracts.base import ContractModel, Sha256
from nope.contracts.enums import ATSKind
from nope.contracts.gateway import DestinationProvenance
from nope.runtime.hashing import sha256_contract


class DiscoverySeed(ContractModel):
    """A URL admitted by an operator or deterministic fixture source.

    A seed is only a discovery input. It neither fetches the URL nor authorizes later
    navigation or submission.
    """

    seed_id: str
    url: str
    ats_hint: ATSKind = ATSKind.UNKNOWN
    provenance: DestinationProvenance


class RawJobSnapshot(ContractModel):
    """Exact source content plus enough identity to reproduce a parse."""

    snapshot_id: Sha256
    source_url: str
    ats_hint: ATSKind
    retrieved_at: AwareDatetime
    content_type: str
    raw_content: str
    content_sha256: Sha256
    artifact_path: str | None = None
    http_metadata: tuple[tuple[str, str], ...] = ()

    @classmethod
    def from_text(
        cls,
        *,
        source_url: str,
        ats_hint: ATSKind,
        retrieved_at: AwareDatetime,
        content_type: str,
        raw_content: str,
        artifact_path: str | None = None,
        http_metadata: Mapping[str, str] | None = None,
    ) -> Self:
        content_sha256 = hashlib.sha256(raw_content.encode("utf-8")).hexdigest()
        normalized_metadata = tuple(
            sorted((str(key).lower(), str(value)) for key, value in (http_metadata or {}).items())
        )
        snapshot_id = sha256_contract(
            {
                "source_url": source_url,
                "retrieved_at": retrieved_at,
                "content_sha256": content_sha256,
            }
        )
        return cls(
            snapshot_id=snapshot_id,
            source_url=source_url,
            ats_hint=ats_hint,
            retrieved_at=retrieved_at,
            content_type=content_type,
            raw_content=raw_content,
            content_sha256=content_sha256,
            artifact_path=artifact_path,
            http_metadata=normalized_metadata,
        )

    @model_validator(mode="after")
    def validate_hashes(self) -> Self:
        actual_content_hash = hashlib.sha256(self.raw_content.encode("utf-8")).hexdigest()
        if actual_content_hash != self.content_sha256:
            raise ValueError("content_sha256 does not match raw_content")
        expected_snapshot_id = sha256_contract(
            {
                "source_url": self.source_url,
                "retrieved_at": self.retrieved_at,
                "content_sha256": self.content_sha256,
            }
        )
        if expected_snapshot_id != self.snapshot_id:
            raise ValueError("snapshot_id does not match snapshot identity")
        return self


class JobIdentity(ContractModel):
    kind: str
    value: str


class JobDeduplicationGroup(ContractModel):
    canonical_job_id: str
    duplicate_job_ids: tuple[str, ...]
    contributing_identities: tuple[JobIdentity, ...]


class CompanyDeduplicationGroup(ContractModel):
    canonical_company_id: str
    duplicate_company_ids: tuple[str, ...]
    contributing_identities: tuple[str, ...]
