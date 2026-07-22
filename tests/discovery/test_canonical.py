from __future__ import annotations

import pytest

from nope.contracts.enums import ATSKind
from nope.discovery.canonical import (
    canonicalize_url,
    make_company,
    normalize_company_name,
    normalize_locations,
    stable_job_fingerprint,
)

pytestmark = pytest.mark.offline


def test_canonical_url_strips_fragment_tracking_and_default_port() -> None:
    assert (
        canonicalize_url(" HTTPS://Jobs.Example.COM:443//roles/7/?b=2&utm_campaign=x&a=1#apply ")
        == "https://jobs.example.com/roles/7?a=1&b=2"
    )


def test_invalid_or_non_http_url_is_rejected() -> None:
    with pytest.raises(ValueError, match="absolute HTTP"):
        canonicalize_url("file:///tmp/job.html")
    with pytest.raises(ValueError, match="credentials"):
        canonicalize_url("https://user:secret@jobs.example.com/role")


def test_company_and_location_normalization_is_stable() -> None:
    assert normalize_company_name(" Acme, Inc. ") == "acme"
    assert normalize_locations((" Bengaluru, India ", "Remote", "remote")) == (
        "Bengaluru, India",
        "Remote",
    )
    assert make_company("Acme, Inc.").company_id == make_company("acme").company_id


def test_job_fingerprint_ignores_cosmetic_variation_but_binds_identity() -> None:
    first = stable_job_fingerprint(
        company_name="Acme, Inc.",
        title="Backend   Engineer",
        locations=("Remote", "Bengaluru"),
        ats_kind=ATSKind.ASHBY,
        source_external_id="job-7",
        canonical_url="https://jobs.example.com/7?utm_source=x",
    )
    second = stable_job_fingerprint(
        company_name="acme",
        title="backend engineer",
        locations=("bengaluru", "remote"),
        ats_kind=ATSKind.ASHBY,
        source_external_id="job-7",
        canonical_url="https://JOBS.example.com/7/",
    )
    changed_identity = stable_job_fingerprint(
        company_name="acme",
        title="backend engineer",
        locations=("bengaluru", "remote"),
        ats_kind=ATSKind.ASHBY,
        source_external_id="job-8",
        canonical_url="https://jobs.example.com/8",
    )

    assert first == second
    assert first != changed_identity
