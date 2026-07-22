from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.config.defaults import DEFAULT_WEB_PROVIDER, ResolvedSafetySettings
from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import (
    DestinationProvenance,
    WebFetchRequest,
    WebSearchHit,
    WebSearchRequest,
)
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.errors import GatewayCapabilityError, GatewayRequestError
from nope.providers.web.guarded import (
    GuardedFetchTransportResponse,
    GuardedSearchTransportResponse,
    GuardedWebGateway,
    GuardedWebLimitError,
)
from nope.security.network_guard import DestinationAdmission, UnsafeDestinationError

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)
SEARCH_IP = "9.9.9.9"
PUBLIC_IP = "8.8.8.8"


class SequenceResolver:
    def __init__(self, *answers: tuple[str, ...]) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, int]] = []

    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        self.calls.append((hostname, port))
        if not self.answers:
            raise AssertionError(f"unexpected DNS resolution for {hostname}:{port}")
        return self.answers.pop(0)


class SequenceFetchTransport:
    def __init__(self, *responses: GuardedFetchTransportResponse) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, frozenset[str], bool, int]] = []

    async def fetch_once(
        self,
        *,
        url: str,
        admitted_ips: frozenset[str],
        follow_redirects: bool,
        maximum_body_bytes: int,
    ) -> GuardedFetchTransportResponse:
        self.calls.append((url, admitted_ips, follow_redirects, maximum_body_bytes))
        if not self.responses:
            raise AssertionError("unexpected fetch transport call")
        return self.responses.pop(0)


class StaticSearchTransport:
    def __init__(self, response: GuardedSearchTransportResponse | None = None) -> None:
        self.response = response or GuardedSearchTransportResponse(
            hits=(), retrieved_at=NOW, peer_ip=SEARCH_IP
        )
        self.calls: list[tuple[str, str, int, int, frozenset[str]]] = []

    async def search_once(
        self,
        *,
        endpoint_url: str,
        query: str,
        maximum_results: int,
        maximum_payload_bytes: int,
        admitted_ips: frozenset[str],
    ) -> GuardedSearchTransportResponse:
        self.calls.append(
            (
                endpoint_url,
                query,
                maximum_results,
                maximum_payload_bytes,
                admitted_ips,
            )
        )
        return self.response


def capabilities(*, run_id: str = "run-1") -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id=run_id,
        mode=RuntimeMode.SHADOW,
        release_id="release-1",
        external_network_allowed=True,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


def offline_capabilities() -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="offline",
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


def search_endpoint() -> DestinationAdmission:
    return DestinationAdmission(
        url="https://search.example.test/api",
        hostname="search.example.test",
        port=443,
        resolved_ips=frozenset({SEARCH_IP}),
        provenance=DestinationProvenance(kind="operator_seed", source_id="search-config"),
        offline=False,
    )


def response(
    status: int = 200,
    *,
    location: str | None = None,
    body: str = "verified public content",
    peer_ip: str = PUBLIC_IP,
) -> GuardedFetchTransportResponse:
    return GuardedFetchTransportResponse(
        status_code=status,
        location=location,
        body_text=body,
        retrieved_at=NOW,
        peer_ip=peer_ip,
    )


def gateway(
    resolver: SequenceResolver,
    fetch_transport: SequenceFetchTransport,
    *,
    search_transport: StaticSearchTransport | None = None,
    runtime_capabilities: RuntimeCapabilities | None = None,
    maximum_hops: int = 5,
    maximum_body_bytes: int = 2_000_000,
    maximum_search_results: int = 10,
    maximum_search_payload_bytes: int = 256_000,
) -> GuardedWebGateway:
    return GuardedWebGateway(
        capabilities=runtime_capabilities or capabilities(),
        fetch_transport=fetch_transport,
        search_transport=search_transport or StaticSearchTransport(),
        search_endpoint=search_endpoint(),
        resolver=resolver,
        maximum_hops=maximum_hops,
        maximum_body_bytes=maximum_body_bytes,
        maximum_search_results=maximum_search_results,
        maximum_search_payload_bytes=maximum_search_payload_bytes,
    )


def fetch_request(
    *,
    runtime_capabilities: RuntimeCapabilities | None = None,
) -> WebFetchRequest:
    return WebFetchRequest(
        request_id="fetch-1",
        url="https://jobs.example.test/opening",
        purpose="role-research",
        provenance=DestinationProvenance(kind="canonical_job", source_id="job-1"),
        capabilities=runtime_capabilities or capabilities(),
    )


@pytest.mark.asyncio
async def test_public_fetch_is_one_guarded_hop_with_redirects_disabled() -> None:
    resolver = SequenceResolver((SEARCH_IP,), (PUBLIC_IP,), (PUBLIC_IP,))
    transport = SequenceFetchTransport(response())
    web = gateway(resolver, transport)

    result = await web.fetch(fetch_request())

    assert result.final_url == "https://jobs.example.test/opening"
    assert result.body_text == "verified public content"
    assert transport.calls == [
        (
            "https://jobs.example.test/opening",
            frozenset({PUBLIC_IP}),
            False,
            2_000_000,
        )
    ]
    counters = web.counters.snapshot()
    assert counters.requests == 1
    assert counters.external_calls == 1
    assert counters.paid_calls == 0


def test_gateway_cannot_be_constructed_for_offline_mode() -> None:
    with pytest.raises(GatewayCapabilityError, match="forbidden in offline"):
        gateway(
            SequenceResolver(),
            SequenceFetchTransport(),
            runtime_capabilities=offline_capabilities(),
        )


def test_safe_defaults_select_fixture_provider_not_guarded_live_gateway() -> None:
    settings = ResolvedSafetySettings()

    assert DEFAULT_WEB_PROVIDER == "fixture"
    assert settings.web_provider == "fixture"
    assert settings.external_network_enabled is False


@pytest.mark.asyncio
async def test_request_capability_mismatch_fails_before_fetch_transport() -> None:
    resolver = SequenceResolver((SEARCH_IP,))
    transport = SequenceFetchTransport(response())
    web = gateway(resolver, transport)

    with pytest.raises(GatewayRequestError, match="differ"):
        await web.fetch(fetch_request(runtime_capabilities=capabilities(run_id="run-2")))
    assert transport.calls == []
    assert web.counters.snapshot().external_calls == 0


@pytest.mark.asyncio
async def test_public_to_private_redirect_is_rejected_before_second_request() -> None:
    resolver = SequenceResolver(
        (SEARCH_IP,),
        (PUBLIC_IP,),
        (PUBLIC_IP,),
        ("127.0.0.1",),
    )
    transport = SequenceFetchTransport(
        response(
            302,
            location="https://internal.example.test/admin",
            body="",
        ),
        response(body="must never be requested"),
    )
    web = gateway(resolver, transport)

    with pytest.raises(UnsafeDestinationError, match="non-public"):
        await web.fetch(fetch_request())
    assert len(transport.calls) == 1
    assert web.counters.snapshot().external_calls == 1


@pytest.mark.asyncio
async def test_peer_outside_pinned_set_is_rejected() -> None:
    resolver = SequenceResolver((SEARCH_IP,), (PUBLIC_IP,), (PUBLIC_IP,))
    transport = SequenceFetchTransport(response(peer_ip="1.1.1.1"))
    web = gateway(resolver, transport)

    with pytest.raises(UnsafeDestinationError, match="outside"):
        await web.fetch(fetch_request())


@pytest.mark.asyncio
async def test_dns_rebinding_is_rejected_after_transport_response() -> None:
    resolver = SequenceResolver((SEARCH_IP,), (PUBLIC_IP,), ("127.0.0.1",))
    transport = SequenceFetchTransport(response())
    web = gateway(resolver, transport)

    with pytest.raises(UnsafeDestinationError, match="non-public"):
        await web.fetch(fetch_request())


@pytest.mark.asyncio
async def test_relative_redirect_is_resolved_admitted_then_requested() -> None:
    resolver = SequenceResolver(
        (SEARCH_IP,),
        (PUBLIC_IP,),
        (PUBLIC_IP,),
        (PUBLIC_IP,),
        (PUBLIC_IP,),
    )
    transport = SequenceFetchTransport(
        response(302, location="../apply/2", body=""),
        response(body="application form"),
    )
    web = gateway(resolver, transport)

    result = await web.fetch(fetch_request())

    assert result.final_url == "https://jobs.example.test/apply/2"
    assert result.redirect_chain == ("https://jobs.example.test/apply/2",)
    assert [call[0] for call in transport.calls] == [
        "https://jobs.example.test/opening",
        "https://jobs.example.test/apply/2",
    ]
    assert web.counters.snapshot().external_calls == 2


@pytest.mark.asyncio
async def test_redirect_hop_bound_stops_before_next_transport_call() -> None:
    resolver = SequenceResolver((SEARCH_IP,), (PUBLIC_IP,), (PUBLIC_IP,))
    transport = SequenceFetchTransport(
        response(302, location="https://next.example.test/", body=""),
        response(body="must never be requested"),
    )
    web = gateway(resolver, transport, maximum_hops=1)

    with pytest.raises(GuardedWebLimitError, match="hop count"):
        await web.fetch(fetch_request())
    assert len(transport.calls) == 1


@pytest.mark.asyncio
async def test_body_bound_is_passed_to_transport_and_verified() -> None:
    resolver = SequenceResolver((SEARCH_IP,), (PUBLIC_IP,), (PUBLIC_IP,))
    transport = SequenceFetchTransport(response(body="12345"))
    web = gateway(resolver, transport, maximum_body_bytes=4)

    with pytest.raises(GuardedWebLimitError, match="body"):
        await web.fetch(fetch_request())
    assert transport.calls[0][3] == 4


@pytest.mark.asyncio
async def test_guarded_search_uses_admitted_endpoint_and_bounded_typed_hits() -> None:
    resolver = SequenceResolver((SEARCH_IP,), (SEARCH_IP,))
    search = StaticSearchTransport(
        GuardedSearchTransportResponse(
            hits=(
                WebSearchHit(
                    title="Public role",
                    url="https://jobs.example.test/opening",
                    snippet="verified snippet",
                    source_id="search-hit-1",
                ),
            ),
            retrieved_at=NOW,
            peer_ip=SEARCH_IP,
        )
    )
    web = gateway(
        resolver,
        SequenceFetchTransport(),
        search_transport=search,
        maximum_search_results=3,
        maximum_search_payload_bytes=1024,
    )

    result = await web.search(
        WebSearchRequest(
            request_id="search-1",
            query="site:jobs.example.test systems",
            purpose="role-discovery",
            capabilities=capabilities(),
            maximum_results=10,
        )
    )

    assert len(result.hits) == 1
    assert search.calls == [
        (
            "https://search.example.test/api",
            "site:jobs.example.test systems",
            3,
            1024,
            frozenset({SEARCH_IP}),
        )
    ]
    assert web.counters.snapshot().external_calls == 1


@pytest.mark.asyncio
async def test_search_rejects_results_over_bound() -> None:
    resolver = SequenceResolver((SEARCH_IP,), (SEARCH_IP,))
    hits = tuple(
        WebSearchHit(
            title=f"Role {index}",
            url=f"https://jobs.example.test/{index}",
            snippet="snippet",
            source_id=f"hit-{index}",
        )
        for index in range(2)
    )
    search = StaticSearchTransport(
        GuardedSearchTransportResponse(hits=hits, retrieved_at=NOW, peer_ip=SEARCH_IP)
    )
    web = gateway(
        resolver,
        SequenceFetchTransport(),
        search_transport=search,
        maximum_search_results=1,
    )

    with pytest.raises(GuardedWebLimitError, match="result count"):
        await web.search(
            WebSearchRequest(
                request_id="search-1",
                query="roles",
                purpose="research",
                capabilities=capabilities(),
                maximum_results=2,
            )
        )


@pytest.mark.asyncio
async def test_guarded_search_rejects_dns_rebinding() -> None:
    resolver = SequenceResolver((SEARCH_IP,), ("127.0.0.1",))
    search = StaticSearchTransport(
        GuardedSearchTransportResponse(hits=(), retrieved_at=NOW, peer_ip=SEARCH_IP)
    )
    web = gateway(
        resolver,
        SequenceFetchTransport(),
        search_transport=search,
    )

    with pytest.raises(UnsafeDestinationError, match="non-public"):
        await web.search(
            WebSearchRequest(
                request_id="search-rebinding",
                query="roles",
                purpose="research",
                capabilities=capabilities(),
                maximum_results=2,
            )
        )
    assert len(search.calls) == 1
