from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from nope.contracts.enums import ATSKind
from nope.discovery.sources.fixture import load_fixture_snapshot
from nope.parsing import (
    AshbyParser,
    ExtractionSource,
    GenericParser,
    GreenhouseParser,
    LeverParser,
    parser_capability,
    parser_for,
)
from nope.parsing.extract import explicit_remote_policy

pytestmark = pytest.mark.offline

FIXTURES = Path(__file__).parent / "fixtures"
RETRIEVED_AT = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)


def snapshot(name: str, ats_kind: ATSKind, source_url: str):  # type: ignore[no-untyped-def]
    return load_fixture_snapshot(
        FIXTURES / name,
        source_url=source_url,
        ats_hint=ats_kind,
        retrieved_at=RETRIEVED_AT,
    )


def test_ashby_structured_payload_maps_canonical_fields_and_evidence() -> None:
    raw = snapshot("ashby_job.json", ATSKind.ASHBY, "https://jobs.ashbyhq.com/orbit/ashby-42")
    result = AshbyParser().parse(raw)

    assert result.extraction_source is ExtractionSource.ATS_STRUCTURED
    assert result.job is not None
    assert result.job.ats_kind is ATSKind.ASHBY
    assert result.job.title == "Backend Software Engineer"
    assert result.job.company_name == "Orbit Labs"
    assert result.job.requested_experience_years.value == 3
    assert result.job.remote_policy.value == "hybrid"
    assert result.job.authorization_text.value is not None
    assert result.job.sponsorship.value == "Visa sponsorship is not available."
    assert result.job.salary.value is not None
    assert result.job.salary.value.currency == "INR"
    assert result.job.application_url == "https://jobs.ashbyhq.com/orbit/ashby-42"
    assert result.job.source_evidence_ids == tuple(item.evidence_id for item in result.evidence)
    assert {item.supports for item in result.evidence} >= {
        "job.authorization_text",
        "job.requested_experience_years",
        "job.sponsorship",
    }
    assert all(item.content_sha256 == raw.content_sha256 for item in result.evidence)
    assert all(item.retrieved_at == RETRIEVED_AT for item in result.evidence)


def test_greenhouse_missing_optional_fields_remain_unknown() -> None:
    raw = snapshot(
        "greenhouse_job.json",
        ATSKind.GREENHOUSE,
        "https://boards.greenhouse.io/atlas/jobs/9981",
    )
    result = GreenhouseParser().parse(raw, company_hint="Atlas Systems")

    assert result.job is not None
    assert result.job.company_name == "Atlas Systems"
    assert result.job.authorization_text.value is None
    assert result.job.authorization_text.confidence == 0.0
    assert result.job.authorization_text.evidence_ids == ()
    assert result.job.sponsorship.value is None
    assert "job.company_name" not in {item.supports for item in result.evidence}


def test_missing_company_identity_fails_instead_of_guessing_from_url() -> None:
    raw = snapshot(
        "greenhouse_job.json",
        ATSKind.GREENHOUSE,
        "https://boards.greenhouse.io/atlas/jobs/9981",
    )
    result = GreenhouseParser().parse(raw)

    assert result.job is None
    assert any(
        issue.blocking
        and issue.code == "missing_required_identity"
        and issue.field == "company_name"
        for issue in result.issues
    )


def test_lever_maps_explicit_graduation_and_responsibilities() -> None:
    raw = snapshot("lever_job.json", ATSKind.LEVER, "https://jobs.lever.co/signal/lever-7")
    result = LeverParser().parse(raw)

    assert result.job is not None
    assert result.job.level == "intern"
    assert result.job.graduation_window.value == "Class of 2027"
    assert result.job.remote_policy.value == "on_site"
    assert result.job.responsibilities == ("Ship APIs", "Add deterministic tests")
    assert result.job.posted_at.value is not None


def test_ats_native_data_wins_over_json_ld_and_html() -> None:
    raw = snapshot(
        "ashby_priority.html",
        ATSKind.ASHBY,
        "https://jobs.ashbyhq.com/priority/native-1",
    )
    result = AshbyParser().parse(raw)

    assert result.job is not None
    assert result.extraction_source is ExtractionSource.ATS_STRUCTURED
    assert result.job.title == "Native Ashby Title"
    assert result.job.company_name == "Priority Corp"


def test_generic_parser_prioritizes_json_ld_but_never_supports_submission() -> None:
    raw = snapshot(
        "generic_jsonld.html",
        ATSKind.GENERIC,
        "https://careers.northstar.example/jobs/north-101",
    )
    result = GenericParser().parse(raw)

    assert result.job is not None
    assert result.extraction_source is ExtractionSource.JSON_LD
    assert result.job.ats_kind is ATSKind.GENERIC
    assert result.job.title == "Junior Backend Developer"
    assert result.job.salary.value is not None
    assert result.job.salary.value.minimum == 70000
    assert parser_capability(ATSKind.GENERIC).submission_supported is False
    assert parser_capability(ATSKind.UNKNOWN).submission_supported is False
    assert GenericParser.submission_supported is False


def test_malformed_page_has_typed_blocking_failure() -> None:
    raw = snapshot(
        "malformed_job.html",
        ATSKind.GENERIC,
        "https://careers.example.com/no-job",
    )
    result = GenericParser().parse(raw)

    assert result.job is None
    assert result.evidence == ()
    assert any(issue.blocking and issue.code == "no_parseable_job_data" for issue in result.issues)


@pytest.mark.parametrize(
    "description",
    (
        "This is not a hybrid role.",
        "The position is not fully remote.",
        "This is not an on-site role.",
    ),
)
def test_negated_workplace_language_remains_unknown(description: str) -> None:
    assert explicit_remote_policy((), description) is None


@pytest.mark.parametrize(
    ("ats_kind", "expected_type"),
    (
        (ATSKind.ASHBY, AshbyParser),
        (ATSKind.GREENHOUSE, GreenhouseParser),
        (ATSKind.LEVER, LeverParser),
        (ATSKind.GENERIC, GenericParser),
        (ATSKind.UNKNOWN, GenericParser),
    ),
)
def test_parser_registry_is_explicit(ats_kind: ATSKind, expected_type: type[object]) -> None:
    assert isinstance(parser_for(ats_kind), expected_type)
