from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from pydantic import Field

from nope.contracts.base import ContractModel
from nope.contracts.jobs import CanonicalJob, Company
from nope.discovery.canonical import (
    canonicalize_url,
    normalize_company_name,
    normalize_identity_text,
    normalize_locations,
)
from nope.discovery.models import (
    CompanyDeduplicationGroup,
    JobDeduplicationGroup,
    JobIdentity,
)


class JobDeduplicationResult(ContractModel):
    unique_jobs: tuple[CanonicalJob, ...]
    groups: tuple[JobDeduplicationGroup, ...]
    duplicate_count: int = Field(ge=0)


class CompanyDeduplicationResult(ContractModel):
    unique_companies: tuple[Company, ...]
    groups: tuple[CompanyDeduplicationGroup, ...]
    duplicate_count: int = Field(ge=0)


def job_identities(job: CanonicalJob) -> tuple[JobIdentity, ...]:
    identities = {
        ("fingerprint", job.fingerprint),
        ("url", canonicalize_url(job.canonical_url)),
        (
            "semantic",
            "|".join(
                (
                    normalize_company_name(job.company_name),
                    normalize_identity_text(job.title),
                    ",".join(
                        normalize_identity_text(location)
                        for location in normalize_locations(job.locations)
                    ),
                    job.opportunity_kind.value,
                )
            ),
        ),
    }
    if job.source_external_id:
        identities.add(
            (
                "external",
                f"{job.ats_kind.value}:{normalize_identity_text(job.source_external_id)}",
            )
        )
    if job.application_url:
        identities.add(("application_url", canonicalize_url(job.application_url)))
    return tuple(JobIdentity(kind=kind, value=value) for kind, value in sorted(identities))


def deduplicate_jobs(jobs: Iterable[CanonicalJob]) -> JobDeduplicationResult:
    """Group equivalent job records, including records whose URL changed.

    Matching is transitive across stable external IDs, canonical URLs, application URLs,
    fingerprints, and normalized company/title/location identities. The highest-quality record is
    retained while every contributing identity remains available for persistence.
    """

    job_list = tuple(jobs)
    if not job_list:
        return JobDeduplicationResult(unique_jobs=(), groups=(), duplicate_count=0)

    parents = list(range(len(job_list)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(left: int, right: int) -> None:
        left_root = find(left)
        right_root = find(right)
        if left_root != right_root:
            parents[max(left_root, right_root)] = min(left_root, right_root)

    seen: dict[tuple[str, str], int] = {}
    identities_by_job: list[tuple[JobIdentity, ...]] = []
    for index, job in enumerate(job_list):
        identities = job_identities(job)
        identities_by_job.append(identities)
        for identity in identities:
            key = (identity.kind, identity.value)
            if key in seen:
                union(index, seen[key])
            else:
                seen[key] = index

    members_by_root: dict[int, list[int]] = defaultdict(list)
    for index in range(len(job_list)):
        members_by_root[find(index)].append(index)

    unique_jobs: list[CanonicalJob] = []
    groups: list[JobDeduplicationGroup] = []
    duplicate_count = 0
    for members in members_by_root.values():
        keeper_index = max(members, key=lambda index: _job_quality(job_list[index], index))
        keeper = job_list[keeper_index]
        duplicates = tuple(
            sorted(job_list[index].job_id for index in members if index != keeper_index)
        )
        all_identities = {
            (identity.kind, identity.value)
            for index in members
            for identity in identities_by_job[index]
        }
        groups.append(
            JobDeduplicationGroup(
                canonical_job_id=keeper.job_id,
                duplicate_job_ids=duplicates,
                contributing_identities=tuple(
                    JobIdentity(kind=kind, value=value) for kind, value in sorted(all_identities)
                ),
            )
        )
        unique_jobs.append(keeper)
        duplicate_count += len(duplicates)

    ordered_pairs = sorted(zip(unique_jobs, groups, strict=True), key=lambda pair: pair[0].job_id)
    return JobDeduplicationResult(
        unique_jobs=tuple(pair[0] for pair in ordered_pairs),
        groups=tuple(pair[1] for pair in ordered_pairs),
        duplicate_count=duplicate_count,
    )


def deduplicate_companies(companies: Iterable[Company]) -> CompanyDeduplicationResult:
    company_list = tuple(companies)
    if not company_list:
        return CompanyDeduplicationResult(unique_companies=(), groups=(), duplicate_count=0)

    parents = list(range(len(company_list)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(left: int, right: int) -> None:
        left_root = find(left)
        right_root = find(right)
        if left_root != right_root:
            parents[max(left_root, right_root)] = min(left_root, right_root)

    seen: dict[str, int] = {}
    identities_by_company: list[set[str]] = []
    for index, company in enumerate(company_list):
        identities = {f"name:{normalize_company_name(company.canonical_name)}"}
        identities.update(f"name:{normalize_company_name(alias)}" for alias in company.aliases)
        if company.canonical_domain:
            identities.add(f"domain:{company.canonical_domain.casefold().rstrip('.')}")
        identities_by_company.append(identities)
        for identity in identities:
            if identity in seen:
                union(index, seen[identity])
            else:
                seen[identity] = index

    members_by_root: dict[int, list[int]] = defaultdict(list)
    for index in range(len(company_list)):
        members_by_root[find(index)].append(index)

    unique: list[Company] = []
    groups: list[CompanyDeduplicationGroup] = []
    duplicates = 0
    for members in members_by_root.values():
        keeper_index = max(
            members,
            key=lambda index: (
                company_list[index].canonical_domain is not None,
                len(company_list[index].aliases),
                -index,
            ),
        )
        keeper = company_list[keeper_index]
        duplicate_ids = tuple(
            sorted(company_list[index].company_id for index in members if index != keeper_index)
        )
        unique.append(keeper)
        groups.append(
            CompanyDeduplicationGroup(
                canonical_company_id=keeper.company_id,
                duplicate_company_ids=duplicate_ids,
                contributing_identities=tuple(
                    sorted(
                        {identity for index in members for identity in identities_by_company[index]}
                    )
                ),
            )
        )
        duplicates += len(duplicate_ids)

    ordered_pairs = sorted(zip(unique, groups, strict=True), key=lambda pair: pair[0].company_id)
    return CompanyDeduplicationResult(
        unique_companies=tuple(pair[0] for pair in ordered_pairs),
        groups=tuple(pair[1] for pair in ordered_pairs),
        duplicate_count=duplicates,
    )


def _job_quality(job: CanonicalJob, original_index: int) -> tuple[float, int, int, int, int]:
    populated_sensitive_fields = sum(
        item.value is not None
        for item in (
            job.remote_policy,
            job.requested_experience_years,
            job.graduation_window,
            job.authorization_text,
            job.sponsorship,
            job.salary,
            job.posted_at,
            job.closes_at,
            job.status,
        )
    )
    return (
        job.parser_confidence,
        populated_sensitive_fields,
        int(job.source_external_id is not None),
        len(job.source_evidence_ids),
        -original_index,
    )
