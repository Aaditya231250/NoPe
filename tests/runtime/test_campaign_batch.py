from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from nope.contracts.enums import ATSKind
from nope.runtime.campaign_batch import (
    CampaignManifest,
    CampaignOptions,
    _reserved_model_call_cost,
)

pytestmark = pytest.mark.offline


def test_campaign_manifest_merges_and_deduplicates_discovery_artifacts(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    shared = {
        "source_id": "a" * 64,
        "ats_kind": "greenhouse",
        "title": "Software Engineer Intern @ Acme",
        "snippet": "Bengaluru, India",
        "url": "https://job-boards.greenhouse.io/acme/jobs/1",
    }
    first.write_text(json.dumps({"jobs": [shared]}), encoding="utf-8")
    second.write_text(
        json.dumps(
            {
                "jobs": [
                    shared,
                    {
                        "source_id": "b" * 64,
                        "ats_kind": "lever",
                        "title": "Backend Engineer at Example Corp",
                        "snippet": "Remote from India",
                        "url": "https://jobs.lever.co/example/123/apply",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = CampaignManifest.from_discovery_files((first, second))

    assert len(manifest.jobs) == 2
    assert manifest.jobs[0].ats_kind is ATSKind.GREENHOUSE
    assert manifest.jobs[0].company_name == "Acme"
    assert manifest.jobs[0].role_title == "Software Engineer Intern"
    assert manifest.jobs[1].company_name == "Example Corp"


def test_campaign_manifest_honors_target_and_ignores_unsupported_ats(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "jobs.json"
    artifact.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "source_id": "x" * 64,
                        "ats_kind": "unknown",
                        "title": "Ignored",
                        "url": "https://example.com/job/1",
                    },
                    {
                        "source_id": "y" * 64,
                        "ats_kind": "ashby",
                        "title": "Engineer @ Valid",
                        "url": "https://jobs.ashbyhq.com/valid/1",
                    },
                    {
                        "source_id": "z" * 64,
                        "ats_kind": "ashby",
                        "title": "Engineer @ Later",
                        "url": "https://jobs.ashbyhq.com/later/2",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = CampaignManifest.from_discovery_files((artifact,), target=1)

    assert len(manifest.jobs) == 1
    assert manifest.jobs[0].company_name == "Valid"


def test_campaign_manifest_collapses_ats_application_suffix_variants(tmp_path: Path) -> None:
    artifact = tmp_path / "jobs.json"
    base = "https://jobs.ashbyhq.com/acme/123"
    artifact.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "source_id": "c" * 64,
                        "ats_kind": "ashby",
                        "title": "Engineer @ Acme",
                        "url": base,
                    },
                    {
                        "source_id": "d" * 64,
                        "ats_kind": "ashby",
                        "title": "Engineer @ Acme",
                        "url": f"{base}/application",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = CampaignManifest.from_discovery_files((artifact,))

    assert len(manifest.jobs) == 1


def test_campaign_manifest_excludes_terminal_ats_identity_suffix_variants(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "jobs.json"
    artifact.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "source_id": "e" * 64,
                        "ats_kind": "ashby",
                        "title": "Engineer @ Terminal",
                        "url": "https://jobs.ashbyhq.com/terminal/123/application",
                    },
                    {
                        "source_id": "f" * 64,
                        "ats_kind": "lever",
                        "title": "Engineer @ Fresh",
                        "url": "https://jobs.lever.co/fresh/456/apply",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    manifest = CampaignManifest.from_discovery_files((artifact,))

    filtered = manifest.excluding_urls(frozenset({"https://jobs.ashbyhq.com/terminal/123"}))

    assert [job.company_name for job in filtered.jobs] == ["Fresh"]


def test_campaign_manifest_excludes_every_role_on_a_terminal_company_board(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "jobs.json"
    artifact.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "source_id": "e" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Platform Engineer @ Terminal",
                        "url": "https://job-boards.greenhouse.io/terminal/jobs/456",
                    },
                    {
                        "source_id": "f" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Backend Engineer @ Fresh",
                        "url": "https://job-boards.greenhouse.io/fresh/jobs/789",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    manifest = CampaignManifest.from_discovery_files((artifact,))

    filtered = manifest.excluding_urls(
        frozenset({"https://boards.greenhouse.io/terminal/jobs/123"})
    )

    assert [job.company_name for job in filtered.jobs] == ["Fresh"]


def test_campaign_manifest_collapses_greenhouse_host_aliases_and_excludes_senior_roles(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "jobs.json"
    artifact.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "source_id": "g" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Software Engineer @ Fresh",
                        "url": "https://boards.greenhouse.io/fresh/jobs/123",
                    },
                    {
                        "source_id": "h" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Software Engineer @ Fresh",
                        "url": "https://job-boards.greenhouse.io/fresh/jobs/123",
                    },
                    {
                        "source_id": "i" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Senior Software Engineer @ Later",
                        "url": "https://job-boards.greenhouse.io/later/jobs/456",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = CampaignManifest.from_discovery_files((artifact,))

    assert len(manifest.jobs) == 1
    assert manifest.jobs[0].company_name == "Fresh"


def test_campaign_manifest_allows_only_one_role_per_company(tmp_path: Path) -> None:
    artifact = tmp_path / "jobs.json"
    artifact.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "source_id": "j" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Backend Engineer @ Acme",
                        "url": "https://job-boards.greenhouse.io/acme/jobs/1",
                    },
                    {
                        "source_id": "k" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Platform Engineer @ Acme",
                        "url": "https://job-boards.greenhouse.io/acme/jobs/2",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = CampaignManifest.from_discovery_files((artifact,))

    assert [job.role_title for job in manifest.jobs] == ["Backend Engineer"]


def test_campaign_manifest_rejects_ats_board_roots_without_concrete_job_id(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "boards.json"
    artifact.write_text(
        json.dumps(
            {
                "jobs": [
                    {
                        "source_id": "g" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Job openings @ Tide",
                        "url": "https://job-boards.greenhouse.io/tide",
                    },
                    {
                        "source_id": "l" * 64,
                        "ats_kind": "lever",
                        "title": "Jobs @ ValGenesis",
                        "url": "https://jobs.lever.co/valgenesis",
                    },
                    {
                        "source_id": "a" * 64,
                        "ats_kind": "ashby",
                        "title": "Jobs @ Reacher",
                        "url": "https://jobs.ashbyhq.com/reacher",
                    },
                    {
                        "source_id": "v" * 64,
                        "ats_kind": "greenhouse",
                        "title": "Backend Engineer @ Valid",
                        "url": "https://job-boards.greenhouse.io/valid/jobs/123",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    manifest = CampaignManifest.from_discovery_files((artifact,))

    assert [job.company_name for job in manifest.jobs] == ["Valid"]


def test_campaign_reserves_conservative_cost_before_concurrent_model_calls(
    tmp_path: Path,
) -> None:
    options = CampaignOptions(
        deployment="fixture",
        resume_path=tmp_path / "resume.pdf",
        output_path=tmp_path / "output",
        database_url="sqlite://",
        reasoning_effort="low",
        input_cost_per_million_usd=Decimal("5"),
        output_cost_per_million_usd=Decimal("30"),
        budget_hard_stop_usd=Decimal("40"),
    )

    assert _reserved_model_call_cost(options) == Decimal("0.37")
    assert options.continue_after_uncertainty is False


def test_campaign_can_explicitly_continue_after_terminal_uncertainty(
    tmp_path: Path,
) -> None:
    options = CampaignOptions(
        deployment="fixture",
        resume_path=tmp_path / "resume.pdf",
        output_path=tmp_path / "output",
        database_url="sqlite://",
        reasoning_effort="low",
        input_cost_per_million_usd=Decimal("5"),
        output_cost_per_million_usd=Decimal("30"),
        budget_hard_stop_usd=Decimal("40"),
        continue_after_uncertainty=True,
    )

    assert options.continue_after_uncertainty is True


@pytest.mark.parametrize("value", (0, 21))
def test_campaign_rejects_assessment_concurrency_outside_bounded_range(
    tmp_path: Path, value: int
) -> None:
    with pytest.raises(ValueError, match="assessment concurrency"):
        CampaignOptions(
            deployment="fixture",
            resume_path=tmp_path / "resume.pdf",
            output_path=tmp_path / "output",
            database_url="sqlite://",
            reasoning_effort="low",
            input_cost_per_million_usd=Decimal("5"),
            output_cost_per_million_usd=Decimal("30"),
            budget_hard_stop_usd=Decimal("40"),
            assessment_concurrency=value,
        )
