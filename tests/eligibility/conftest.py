from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from nope.contracts.enums import ATSKind, FitTier, OpportunityKind
from nope.contracts.evidence import EvidenceBoundValue
from nope.contracts.jobs import CanonicalJob
from nope.policy.models import (
    ApplicationPolicy,
    AuthorizationPolicy,
    EligibilityPolicy,
    EvidenceThresholdPolicy,
    LocationPolicy,
    RolePolicy,
)


@pytest.fixture
def eligibility_policy() -> EligibilityPolicy:
    return EligibilityPolicy(
        evidence=EvidenceThresholdPolicy(research_minimum=0.5, hard_reject_minimum=0.9),
        authorization=AuthorizationPolicy(
            citizenships=frozenset({"India"}),
            current_work_authorization_by_country={
                "India": True,
                "United States": False,
                "Canada": False,
                "United Kingdom": False,
            },
            requires_sponsorship_by_country={
                "India": False,
                "United States": True,
                "Canada": True,
                "United Kingdom": True,
            },
            allow_apply_when_sponsorship_unknown=True,
            sponsorship_unknown_allowed_tiers=frozenset({FitTier.A, FitTier.B}),
        ),
        location=LocationPolicy(
            willing_to_relocate=True,
            allowed_countries=frozenset(
                {"India", "United States", "Canada", "United Kingdom", "Singapore"}
            ),
            prohibited_countries=frozenset(),
            remote_from_india_allowed=True,
            on_site_allowed=True,
            hybrid_allowed=True,
        ),
        roles=RolePolicy(
            allowed_families=frozenset({"software_engineering", "backend"}),
            prohibited_families=frozenset({"quantitative_trading", "engineering_management"}),
            maximum_requested_experience_years=Decimal("2"),
            tier_a_maximum_requested_experience_years=Decimal("3"),
            allow_stretch_roles=True,
        ),
        application=ApplicationPolicy(
            minimum_fit_score=0.72,
            maximum_applications_per_company=5,
        ),
        candidate_graduation_year=2027,
    )


def evidence[T](
    value: T | None,
    *,
    confidence: float = 0.95,
    evidence_ids: tuple[str, ...] = ("evidence-1",),
) -> EvidenceBoundValue[T]:
    return EvidenceBoundValue[T](
        value=value,
        evidence_ids=evidence_ids,
        confidence=confidence,
        observed_at=datetime(2026, 7, 22, tzinfo=UTC),
    )


def make_job(
    *,
    country: str = "India",
    sponsorship: str | None = None,
    sponsorship_confidence: float = 0.95,
    experience: Decimal | None = Decimal("2"),
    experience_confidence: float = 0.95,
    role_family: str = "software_engineering",
    title: str = "Software Engineer",
    level: str | None = "early_career",
    parser_confidence: float = 0.98,
    status: str | None = "open",
    status_confidence: float = 0.95,
    graduation_window: str | None = None,
    authorization_text: str | None = None,
    remote_policy: str | None = "hybrid",
) -> CanonicalJob:
    return CanonicalJob(
        schema_version=1,
        job_id="job-1",
        fingerprint="1" * 64,
        opportunity_kind=OpportunityKind.JOB,
        ats_kind=ATSKind.GREENHOUSE,
        source_external_id="external-1",
        application_url="https://boards.greenhouse.io/example/jobs/1",
        canonical_url="https://boards.greenhouse.io/example/jobs/1",
        company_id="company-1",
        company_name="Example",
        title=title,
        role_family=role_family,
        level=level,
        employment_type="full_time",
        locations=(country,),
        remote_policy=evidence(remote_policy),
        requested_experience_years=evidence(
            experience,
            confidence=experience_confidence,
        ),
        graduation_window=evidence(graduation_window),
        required_skills=("Python",),
        preferred_skills=(),
        responsibilities=("Build reliable systems",),
        authorization_text=evidence(authorization_text),
        sponsorship=evidence(sponsorship, confidence=sponsorship_confidence),
        salary=evidence(None),
        posted_at=evidence(datetime(2026, 7, 20, tzinfo=UTC)),
        closes_at=evidence(None),
        status=evidence(status, confidence=status_confidence),
        parser_confidence=parser_confidence,
        source_evidence_ids=("evidence-1",),
    )
