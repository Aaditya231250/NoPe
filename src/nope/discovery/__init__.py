"""Deterministic job discovery, snapshotting, canonicalization, and deduplication."""

from nope.discovery.canonical import (
    canonicalize_url,
    make_company,
    normalize_company_name,
    stable_job_fingerprint,
    stable_job_id,
)
from nope.discovery.deduplication import (
    CompanyDeduplicationResult,
    JobDeduplicationResult,
    deduplicate_companies,
    deduplicate_jobs,
)
from nope.discovery.models import DiscoverySeed, RawJobSnapshot

__all__ = [
    "CompanyDeduplicationResult",
    "DiscoverySeed",
    "JobDeduplicationResult",
    "RawJobSnapshot",
    "canonicalize_url",
    "deduplicate_companies",
    "deduplicate_jobs",
    "make_company",
    "normalize_company_name",
    "stable_job_fingerprint",
    "stable_job_id",
]
