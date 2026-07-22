from __future__ import annotations

from typing import TypeVar

from pydantic import AwareDatetime

from nope.contracts.base import Confidence, ContractModel, Sha256

T = TypeVar("T")


class SourceEvidence(ContractModel):
    evidence_id: str
    source_kind: str
    source_locator: str
    retrieved_at: AwareDatetime
    content_sha256: Sha256
    supports: str
    confidence: Confidence
    artifact_path: str | None = None


class EvidenceBoundValue[T](ContractModel):
    value: T | None
    evidence_ids: tuple[str, ...] = ()
    confidence: Confidence
    observed_at: AwareDatetime | None = None
