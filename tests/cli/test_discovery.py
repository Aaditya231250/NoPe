from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.cli.discovery import _build_discovery_queries, _discover_with_azure
from nope.contracts.enums import ATSKind, RuntimeMode
from nope.contracts.gateway import (
    WebFetchRequest,
    WebFetchResult,
    WebSearchHit,
    WebSearchRequest,
    WebSearchResult,
)
from nope.contracts.runtime import RuntimeCapabilities

pytestmark = pytest.mark.offline


class _RecordingWebGateway:
    def __init__(self, results: tuple[WebSearchResult, ...]) -> None:
        self._results = list(results)
        self.requests: list[WebSearchRequest] = []

    async def fetch(self, request: WebFetchRequest) -> WebFetchResult:
        raise AssertionError(f"discovery must not fetch {request.url}")

    async def search(self, request: WebSearchRequest) -> WebSearchResult:
        self.requests.append(request)
        if not self._results:
            raise AssertionError("unexpected paid search call")
        return self._results.pop(0).model_copy(update={"request_id": request.request_id})


def _capabilities() -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="offline-discovery-test",
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=True,
    )


def _result(*hits: WebSearchHit) -> WebSearchResult:
    return WebSearchResult(
        request_id="fixture-search",
        hits=hits,
        retrieved_at=datetime(2026, 7, 24, tzinfo=UTC),
    )


def _hit(number: int, *, title: str, url: str, snippet: str = "Active role") -> WebSearchHit:
    return WebSearchHit(
        title=title,
        url=url,
        snippet=snippet,
        source_id=f"source-{number}",
    )


def test_query_plan_is_stable_precise_and_quality_first() -> None:
    plan = _build_discovery_queries()

    assert len(plan) > 500
    assert plan[0].strategy == "role_first"
    assert plan[0].ats_kind.value == "ashby"
    assert '"Backend Software Engineer"' in plan[0].render()
    assert "early-career (0-2 years)" in plan[0].render()
    assert "located in India" in plan[0].render()
    assert "site:jobs.ashbyhq.com" in plan[0].render()
    company_query = next(query for query in plan if query.strategy == "company_first")
    assert company_query.company == "Anthropic"
    assert 'company "Anthropic"' in company_query.render()


@pytest.mark.asyncio
async def test_discovery_filters_and_deduplicates_before_admission() -> None:
    gateway = _RecordingWebGateway(
        (
            _result(
                _hit(
                    1,
                    title="Backend Engineer",
                    url="https://jobs.lever.co/acme/role-1/apply?source=search",
                ),
                _hit(
                    2,
                    title="Backend Engineer",
                    url="https://jobs.lever.co/acme/role-1",
                ),
                _hit(
                    3,
                    title="Backend Engineer",
                    url="https://www.linkedin.com/jobs/view/123",
                ),
                _hit(
                    4,
                    title="Senior Platform Engineer",
                    url="https://jobs.ashbyhq.com/acme/senior-role",
                ),
                _hit(
                    5,
                    title="Software Engineer",
                    url="https://job-boards.greenhouse.io/acme/jobs/22",
                    snippet="This job is no longer available.",
                ),
                _hit(
                    6,
                    title="Quantitative Developer",
                    url="https://jobs.lever.co/fund/role-3",
                ),
                _hit(
                    7,
                    title="Acme jobs",
                    url="https://job-boards.greenhouse.io/acme",
                ),
                _hit(
                    8,
                    title="ML Systems Engineer",
                    url="https://boards.greenhouse.io/acme/jobs/44?gh_src=search",
                ),
                _hit(
                    9,
                    title="ML Systems Engineer",
                    url="https://job-boards.greenhouse.io/acme/jobs/44",
                ),
                _hit(
                    10,
                    title="Infrastructure Engineer",
                    url="https://jobs.ashbyhq.com/rocket/role-5/application",
                ),
            ),
        )
    )

    payload = await _discover_with_azure(
        gateway=gateway,
        capabilities=_capabilities(),
        target=10,
        maximum_calls=1,
        query_offset=0,
    )

    assert payload["unique_jobs"] == 3
    assert payload["counters"] == {
        "raw_results": 10,
        "supported_ats_results": 9,
        "unsupported_ats_results": 1,
        "invalid_or_non_job_urls": 1,
        "duplicate_results": 2,
        "rejected_obvious_leads": 3,
        "rejected_obvious_senior": 1,
        "rejected_closed": 1,
        "rejected_quant": 1,
        "target_overflow_results": 0,
        "failed_search_calls": 0,
        "admitted_leads": 3,
    }
    jobs = payload["jobs"]
    assert isinstance(jobs, list)
    assert [job["url"] for job in jobs] == [
        "https://jobs.lever.co/acme/role-1",
        "https://boards.greenhouse.io/acme/jobs/44",
        "https://jobs.ashbyhq.com/rocket/role-5",
    ]
    assert all(job["discovery_strategy"] == "role_first" for job in jobs)


@pytest.mark.asyncio
async def test_discovery_stops_paid_searches_as_soon_as_target_is_met() -> None:
    gateway = _RecordingWebGateway(
        (
            _result(
                _hit(
                    1,
                    title="Backend Engineer",
                    url="https://jobs.ashbyhq.com/acme/role-1",
                )
            ),
        )
    )

    payload = await _discover_with_azure(
        gateway=gateway,
        capabilities=_capabilities(),
        target=1,
        maximum_calls=50,
        query_offset=0,
    )

    assert payload["search_calls"] == 1
    assert payload["unique_jobs"] == 1
    assert len(gateway.requests) == 1
    assert gateway.requests[0].maximum_results == 20


@pytest.mark.asyncio
async def test_discovery_filters_query_plan_and_runs_bounded_concurrently() -> None:
    gateway = _RecordingWebGateway((_result(), _result()))

    payload = await _discover_with_azure(
        gateway=gateway,
        capabilities=_capabilities(),
        target=10,
        maximum_calls=2,
        query_offset=0,
        ats_kind=ATSKind.GREENHOUSE,
        concurrency=2,
    )

    assert payload["search_calls"] == 2
    assert payload["requested_ats_kind"] == "greenhouse"
    assert payload["concurrency"] == 2
    assert len(gateway.requests) == 2
    assert all("site:job-boards.greenhouse.io" in request.query for request in gateway.requests)
