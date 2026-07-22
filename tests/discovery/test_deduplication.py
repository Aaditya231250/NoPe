from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from nope.contracts.enums import ATSKind
from nope.contracts.jobs import Company
from nope.discovery.canonical import stable_job_fingerprint, stable_job_id
from nope.discovery.deduplication import deduplicate_companies, deduplicate_jobs
from nope.discovery.sources.fixture import load_fixture_snapshot
from nope.parsing.ashby import AshbyParser

pytestmark = pytest.mark.offline


def parsed_job():  # type: ignore[no-untyped-def]
    fixture = Path(__file__).parents[1] / "parsing" / "fixtures" / "ashby_job.json"
    snapshot = load_fixture_snapshot(
        fixture,
        source_url="https://jobs.ashbyhq.com/orbit/ashby-42",
        ats_hint=ATSKind.ASHBY,
        retrieved_at=datetime(2026, 7, 22, tzinfo=UTC),
    )
    result = AshbyParser().parse(snapshot)
    assert result.job is not None
    return result.job


def test_changed_url_deduplicates_by_external_and_semantic_identities() -> None:
    original = parsed_job()
    changed_url = "https://jobs.ashbyhq.com/orbit/backend-v2"
    changed_fingerprint = stable_job_fingerprint(
        company_name=original.company_name,
        title=original.title,
        locations=original.locations,
        ats_kind=original.ats_kind,
        source_external_id=original.source_external_id,
        canonical_url=changed_url,
    )
    newer = original.model_copy(
        update={
            "job_id": stable_job_id(changed_fingerprint, original.opportunity_kind),
            "fingerprint": changed_fingerprint,
            "canonical_url": changed_url,
            "parser_confidence": 0.99,
        }
    )

    result = deduplicate_jobs((original, newer))

    assert result.duplicate_count == 1
    assert result.unique_jobs == (newer,)
    assert result.groups[0].duplicate_job_ids == (original.job_id,)
    assert {identity.kind for identity in result.groups[0].contributing_identities} >= {
        "external",
        "semantic",
        "url",
    }


def test_distinct_job_identity_remains_separate() -> None:
    original = parsed_job()
    other_url = "https://jobs.ashbyhq.com/orbit/data-9"
    fingerprint = stable_job_fingerprint(
        company_name=original.company_name,
        title="Data Engineer",
        locations=("Example Target Companyrabad, India",),
        ats_kind=original.ats_kind,
        source_external_id="ashby-99",
        canonical_url=other_url,
    )
    other = original.model_copy(
        update={
            "job_id": stable_job_id(fingerprint, original.opportunity_kind),
            "fingerprint": fingerprint,
            "title": "Data Engineer",
            "locations": ("Example Target Companyrabad, India",),
            "source_external_id": "ashby-99",
            "canonical_url": other_url,
            "application_url": other_url,
        }
    )

    result = deduplicate_jobs((original, other))

    assert result.duplicate_count == 0
    assert len(result.unique_jobs) == 2


def test_company_deduplication_uses_domains_names_and_aliases() -> None:
    first = Company(
        company_id="company-one",
        canonical_name="Acme, Inc.",
        canonical_domain="acme.example",
        aliases=(),
    )
    second = Company(
        company_id="company-two",
        canonical_name="Acme Technologies",
        canonical_domain="acme.example",
        aliases=("Acme",),
    )
    third = Company(
        company_id="company-three",
        canonical_name="Different Labs",
        canonical_domain="different.example",
        aliases=(),
    )

    result = deduplicate_companies((first, second, third))

    assert result.duplicate_count == 1
    assert len(result.unique_companies) == 2
    acme_group = next(group for group in result.groups if group.duplicate_company_ids)
    assert acme_group.canonical_company_id == "company-two"
    assert acme_group.duplicate_company_ids == ("company-one",)
