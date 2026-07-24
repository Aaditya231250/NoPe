import pytest

from nope.browser.navigation import application_form_url
from nope.contracts.enums import ATSKind

pytestmark = pytest.mark.offline


@pytest.mark.parametrize(
    ("ats_kind", "source", "expected"),
    (
        (
            ATSKind.ASHBY,
            "https://jobs.ashbyhq.com/acme/job-id/",
            "https://jobs.ashbyhq.com/acme/job-id/application",
        ),
        (
            ATSKind.LEVER,
            "https://jobs.lever.co/acme/job-id",
            "https://jobs.lever.co/acme/job-id/apply",
        ),
        (
            ATSKind.LEVER,
            "https://jobs.lever.co/acme/job-id/apply",
            "https://jobs.lever.co/acme/job-id/apply",
        ),
        (
            ATSKind.GREENHOUSE,
            "https://job-boards.greenhouse.io/acme/jobs/1",
            "https://job-boards.greenhouse.io/acme/jobs/1",
        ),
    ),
)
def test_application_form_url_uses_supported_ats_route(
    ats_kind: ATSKind, source: str, expected: str
) -> None:
    assert application_form_url(source, ats_kind, offline=False) == expected


def test_application_form_url_never_rewrites_offline_fixture() -> None:
    source = "http://127.0.0.1:8000/ashby/job"
    assert application_form_url(source, ATSKind.ASHBY, offline=True) == source
