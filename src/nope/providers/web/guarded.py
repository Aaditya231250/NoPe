from __future__ import annotations

import asyncio
import hashlib
from typing import Literal, Protocol
from urllib.parse import urljoin

from pydantic import AwareDatetime, Field

from nope.contracts.base import ContractModel
from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import (
    DestinationProvenance,
    WebFetchRequest,
    WebFetchResult,
    WebSearchHit,
    WebSearchRequest,
    WebSearchResult,
)
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.counters import GatewayCounters
from nope.providers.errors import (
    GatewayCapabilityError,
    GatewayRequestError,
    ProviderFailureError,
    ProviderTimeoutError,
)
from nope.security.network_guard import (
    DestinationAdmission,
    HostResolver,
    UnsafeDestinationError,
    admit_destination,
    revalidate_connection,
    validate_destination_url,
)

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class GuardedWebResponseError(ValueError):
    """Raised when a transport response violates the guarded web contract."""


class GuardedWebLimitError(GuardedWebResponseError):
    """Raised when a response, redirect chain, or search result exceeds a bound."""


class GuardedWebTransportFailure(RuntimeError):
    """Expected failure emitted by an injected one-hop/search transport."""


class GuardedFetchTransportResponse(ContractModel):
    status_code: int = Field(ge=100, le=599)
    location: str | None = None
    body_text: str
    retrieved_at: AwareDatetime
    peer_ip: str


class GuardedSearchTransportResponse(ContractModel):
    hits: tuple[WebSearchHit, ...] = Field(max_length=20)
    retrieved_at: AwareDatetime
    peer_ip: str


class GuardedFetchTransport(Protocol):
    """Transport seam whose implementation must never follow a redirect."""

    async def fetch_once(
        self,
        *,
        url: str,
        admitted_ips: frozenset[str],
        follow_redirects: Literal[False],
        maximum_body_bytes: int,
    ) -> GuardedFetchTransportResponse: ...


class GuardedSearchTransport(Protocol):
    async def search_once(
        self,
        *,
        endpoint_url: str,
        query: str,
        maximum_results: int,
        maximum_payload_bytes: int,
        admitted_ips: frozenset[str],
    ) -> GuardedSearchTransportResponse: ...


class GuardedWebGateway:
    """Non-default external WebGateway with per-hop DNS/IP admission.

    It contains no HTTP client or provider SDK. A runtime must explicitly construct
    it with external capabilities, admitted search endpoint, resolver, and transports.
    """

    def __init__(
        self,
        *,
        capabilities: RuntimeCapabilities,
        fetch_transport: GuardedFetchTransport,
        search_transport: GuardedSearchTransport,
        search_endpoint: DestinationAdmission,
        resolver: HostResolver,
        counters: GatewayCounters | None = None,
        maximum_hops: int = 5,
        maximum_body_bytes: int = 2_000_000,
        maximum_search_results: int = 10,
        maximum_search_payload_bytes: int = 256_000,
        timeout_seconds: float = 30.0,
    ) -> None:
        _validate_external_capabilities(capabilities)
        if search_endpoint.offline:
            raise GatewayCapabilityError("guarded search requires an external endpoint")
        if maximum_hops <= 0:
            raise ValueError("maximum_hops must be positive")
        if maximum_body_bytes <= 0 or maximum_search_payload_bytes <= 0:
            raise ValueError("web response size bounds must be positive")
        if maximum_search_results <= 0 or maximum_search_results > 20:
            raise ValueError("maximum_search_results must be between 1 and 20")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        admitted_search_endpoint = admit_destination(
            search_endpoint.url,
            provenance=search_endpoint.provenance,
            offline=False,
            resolver=resolver,
        )
        if admitted_search_endpoint.resolved_ips != search_endpoint.resolved_ips:
            raise GatewayRequestError("search endpoint admission is stale or inconsistent")
        self._capabilities = capabilities
        self._fetch_transport = fetch_transport
        self._search_transport = search_transport
        self._search_endpoint = admitted_search_endpoint
        self._resolver = resolver
        self.counters = counters or GatewayCounters()
        self._maximum_hops = maximum_hops
        self._maximum_body_bytes = maximum_body_bytes
        self._maximum_search_results = maximum_search_results
        self._maximum_search_payload_bytes = maximum_search_payload_bytes
        self._timeout_seconds = timeout_seconds

    async def fetch(self, request: WebFetchRequest) -> WebFetchResult:
        self.counters.increment("requests")
        try:
            self._validate_request_capabilities(request.capabilities)
            return await self._fetch_admitted(request)
        except (
            GatewayCapabilityError,
            GatewayRequestError,
            GuardedWebResponseError,
            ProviderFailureError,
            ProviderTimeoutError,
            UnsafeDestinationError,
        ):
            self.counters.increment("failures")
            raise

    async def _fetch_admitted(self, request: WebFetchRequest) -> WebFetchResult:
        redirect_chain: list[str] = []
        admission = admit_destination(
            request.url,
            provenance=request.provenance,
            offline=False,
            resolver=self._resolver,
        )
        for hop_number in range(1, self._maximum_hops + 1):
            response = await self._fetch_one(admission)
            self._check_body_bound(response.body_text)
            if response.status_code not in _REDIRECT_STATUSES:
                return WebFetchResult(
                    request_id=request.request_id,
                    final_url=admission.url,
                    status_code=response.status_code,
                    body_text=response.body_text,
                    content_sha256=hashlib.sha256(response.body_text.encode()).hexdigest(),
                    retrieved_at=response.retrieved_at,
                    redirect_chain=tuple(redirect_chain),
                )
            if response.location is None or not response.location.strip():
                raise GuardedWebResponseError("redirect response is missing Location")
            if hop_number == self._maximum_hops:
                raise GuardedWebLimitError("redirect chain exceeds maximum hop count")
            next_url = urljoin(admission.url, response.location)
            # Admission happens before the loop permits another transport call.
            admission = admit_destination(
                next_url,
                provenance=request.provenance,
                offline=False,
                resolver=self._resolver,
            )
            redirect_chain.append(admission.url)
        raise GuardedWebLimitError("guarded fetch exhausted its bounded hop loop")

    async def _fetch_one(
        self,
        admission: DestinationAdmission,
    ) -> GuardedFetchTransportResponse:
        self.counters.increment("external_calls")
        try:
            async with asyncio.timeout(self._timeout_seconds):
                response = await self._fetch_transport.fetch_once(
                    url=admission.url,
                    admitted_ips=admission.resolved_ips,
                    follow_redirects=False,
                    maximum_body_bytes=self._maximum_body_bytes,
                )
        except TimeoutError as error:
            raise ProviderTimeoutError("guarded web fetch timed out") from error
        except GuardedWebTransportFailure as error:
            raise ProviderFailureError("guarded web fetch transport failed") from error
        revalidate_connection(
            admission,
            resolver=self._resolver,
            peer_ip=response.peer_ip,
        )
        return response

    async def search(self, request: WebSearchRequest) -> WebSearchResult:
        self.counters.increment("requests")
        try:
            self._validate_request_capabilities(request.capabilities)
            maximum_results = min(request.maximum_results, self._maximum_search_results)
            response = await self._search_once(request.query, maximum_results)
            if len(response.hits) > maximum_results:
                raise GuardedWebLimitError("search transport exceeded requested result count")
            self._validate_search_hits(response.hits)
            return WebSearchResult(
                request_id=request.request_id,
                hits=response.hits,
                retrieved_at=response.retrieved_at,
            )
        except (
            GatewayCapabilityError,
            GatewayRequestError,
            GuardedWebResponseError,
            ProviderFailureError,
            ProviderTimeoutError,
            UnsafeDestinationError,
        ):
            self.counters.increment("failures")
            raise

    async def _search_once(
        self,
        query: str,
        maximum_results: int,
    ) -> GuardedSearchTransportResponse:
        self.counters.increment("external_calls")
        try:
            async with asyncio.timeout(self._timeout_seconds):
                response = await self._search_transport.search_once(
                    endpoint_url=self._search_endpoint.url,
                    query=query,
                    maximum_results=maximum_results,
                    maximum_payload_bytes=self._maximum_search_payload_bytes,
                    admitted_ips=self._search_endpoint.resolved_ips,
                )
        except TimeoutError as error:
            raise ProviderTimeoutError("guarded web search timed out") from error
        except GuardedWebTransportFailure as error:
            raise ProviderFailureError("guarded web search transport failed") from error
        revalidate_connection(
            self._search_endpoint,
            resolver=self._resolver,
            peer_ip=response.peer_ip,
        )
        return response

    def _validate_request_capabilities(self, capabilities: RuntimeCapabilities) -> None:
        if capabilities != self._capabilities:
            raise GatewayRequestError("request capabilities differ from gateway construction")
        _validate_external_capabilities(capabilities)

    def _check_body_bound(self, body_text: str) -> None:
        if len(body_text.encode()) > self._maximum_body_bytes:
            raise GuardedWebLimitError("web response body exceeds configured byte limit")

    def _validate_search_hits(self, hits: tuple[WebSearchHit, ...]) -> None:
        payload_size = 0
        for hit in hits:
            payload_size += len((hit.title + hit.url + hit.snippet + hit.source_id).encode())
            validate_destination_url(
                hit.url,
                provenance=DestinationProvenance(
                    kind="research_citation",
                    source_id=hit.source_id,
                ),
                offline=False,
            )
        if payload_size > self._maximum_search_payload_bytes:
            raise GuardedWebLimitError("search response exceeds configured byte limit")


def _validate_external_capabilities(capabilities: RuntimeCapabilities) -> None:
    if capabilities.mode is RuntimeMode.OFFLINE_FIXTURE:
        raise GatewayCapabilityError("guarded web gateway is forbidden in offline mode")
    if not capabilities.external_network_allowed:
        raise GatewayCapabilityError("guarded web gateway requires external network capability")
