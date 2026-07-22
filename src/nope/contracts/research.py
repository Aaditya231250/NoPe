from __future__ import annotations

from pydantic import AwareDatetime

from nope.contracts.base import Confidence, ContractModel, Sha256


class ResearchEvidence(ContractModel):
    evidence_id: str
    company_id: str
    job_id: str | None
    topic: str
    claim: str
    source_url: str
    source_sha256: Sha256
    retrieved_at: AwareDatetime
    support_text: str
    confidence: Confidence

