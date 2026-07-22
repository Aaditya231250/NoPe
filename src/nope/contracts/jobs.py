from __future__ import annotations

from decimal import Decimal

from pydantic import AwareDatetime, Field

from nope.contracts.base import Confidence, ContractModel, Sha256
from nope.contracts.enums import ATSKind, OpportunityKind
from nope.contracts.evidence import EvidenceBoundValue


class SalaryRange(ContractModel):
    minimum: Decimal | None = Field(default=None, ge=0)
    maximum: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None
    period: str | None = None


class Company(ContractModel):
    company_id: str
    canonical_name: str
    canonical_domain: str | None = None
    aliases: tuple[str, ...] = ()


class CanonicalJob(ContractModel):
    schema_version: int = 1
    job_id: str
    fingerprint: Sha256
    opportunity_kind: OpportunityKind
    ats_kind: ATSKind
    source_external_id: str | None
    application_url: str | None
    canonical_url: str
    company_id: str
    company_name: str
    title: str
    role_family: str
    level: str | None
    employment_type: str | None
    locations: tuple[str, ...]
    remote_policy: EvidenceBoundValue[str]
    requested_experience_years: EvidenceBoundValue[Decimal]
    graduation_window: EvidenceBoundValue[str]
    required_skills: tuple[str, ...]
    preferred_skills: tuple[str, ...]
    responsibilities: tuple[str, ...]
    authorization_text: EvidenceBoundValue[str]
    sponsorship: EvidenceBoundValue[str]
    salary: EvidenceBoundValue[SalaryRange]
    posted_at: EvidenceBoundValue[AwareDatetime]
    closes_at: EvidenceBoundValue[AwareDatetime]
    status: EvidenceBoundValue[str]
    parser_confidence: Confidence
    source_evidence_ids: tuple[str, ...]
