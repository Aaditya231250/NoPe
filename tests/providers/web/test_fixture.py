from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import (
    DestinationProvenance,
    WebFetchRequest,
    WebSearchHit,
    WebSearchRequest,
)
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.errors import FixtureNotFoundError, GatewayCapabilityError
from nope.providers.web.fixture import FixtureFetch, FixtureSearch, FixtureWebGateway

pytestmark = pytest.mark.offline


class NoDnsResolver:
    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        raise AssertionError(f"offline fixture should not query DNS: {hostname}:{port}")


def capabilities() -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="run-1",
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


def gateway() -> FixtureWebGateway:
    now = datetime(2026, 7, 22, tzinfo=UTC)
    return FixtureWebGateway(
        fetches={
            "http://localhost:8123/company": FixtureFetch(
                body_text="Company builds a verified systems product.",
                status_code=200,
                retrieved_at=now,
            )
        },
        searches={
            "company systems": FixtureSearch(
                hits=(
                    WebSearchHit(
                        title="Fixture company",
                        url="http://localhost:8123/company",
                        snippet="systems",
                        source_id="fixture-company",
                    ),
                ),
                retrieved_at=now,
            )
        },
        resolver=NoDnsResolver(),
    )


@pytest.mark.asyncio
async def test_fixture_fetch_and_search_have_zero_external_calls() -> None:
    web = gateway()
    fetch = await web.fetch(
        WebFetchRequest(
            request_id="fetch-1",
            url="http://localhost:8123/company",
            purpose="research",
            provenance=DestinationProvenance(
                kind="offline_fixture", source_id="fixture-company"
            ),
            capabilities=capabilities(),
        )
    )
    search = await web.search(
        WebSearchRequest(
            request_id="search-1",
            query="company systems",
            purpose="research",
            capabilities=capabilities(),
            maximum_results=1,
        )
    )

    assert fetch.content_sha256
    assert search.hits[0].source_id == "fixture-company"
    counters = web.counters.snapshot()
    assert counters.requests == 2
    assert counters.fixture_calls == 2
    assert counters.external_calls == 0
    assert counters.paid_calls == 0


@pytest.mark.asyncio
async def test_missing_fixture_fails_without_network_fallback() -> None:
    web = gateway()
    with pytest.raises(FixtureNotFoundError):
        await web.fetch(
            WebFetchRequest(
                request_id="missing",
                url="http://localhost:8123/missing",
                purpose="research",
                provenance=DestinationProvenance(
                    kind="offline_fixture", source_id="missing"
                ),
                capabilities=capabilities(),
            )
        )
    assert web.counters.snapshot().external_calls == 0


@pytest.mark.asyncio
async def test_fixture_gateway_refuses_shadow_mode() -> None:
    shadow = capabilities().model_copy(update={"mode": RuntimeMode.SHADOW})
    web = gateway()
    with pytest.raises(GatewayCapabilityError):
        await web.search(
            WebSearchRequest(
                request_id="search",
                query="company systems",
                purpose="research",
                capabilities=shadow,
                maximum_results=1,
            )
        )
