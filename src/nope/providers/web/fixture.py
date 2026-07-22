from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime

from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import (
    WebFetchRequest,
    WebFetchResult,
    WebSearchHit,
    WebSearchRequest,
    WebSearchResult,
)
from nope.providers.counters import GatewayCounters
from nope.providers.errors import FixtureNotFoundError, GatewayCapabilityError
from nope.security.network_guard import HostResolver, admit_redirect_chain


@dataclass(frozen=True, slots=True)
class FixtureFetch:
    body_text: str
    status_code: int
    retrieved_at: datetime
    final_url: str | None = None
    redirect_chain: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FixtureSearch:
    hits: tuple[WebSearchHit, ...]
    retrieved_at: datetime


class FixtureWebGateway:
    """In-memory WebGateway that cannot open sockets or fetch public URLs."""

    def __init__(
        self,
        *,
        fetches: dict[str, FixtureFetch],
        searches: dict[str, FixtureSearch],
        resolver: HostResolver,
        counters: GatewayCounters | None = None,
        maximum_redirects: int = 5,
    ) -> None:
        self._fetches = dict(fetches)
        self._searches = dict(searches)
        self._resolver = resolver
        self._maximum_redirects = maximum_redirects
        self.counters = counters or GatewayCounters()

    @staticmethod
    def _validate_capabilities(request: WebFetchRequest | WebSearchRequest) -> None:
        capabilities = request.capabilities
        if capabilities.mode is not RuntimeMode.OFFLINE_FIXTURE:
            raise GatewayCapabilityError("fixture web provider is restricted to offline mode")
        if capabilities.external_network_allowed:
            raise GatewayCapabilityError(
                "fixture web provider received external network capability"
            )

    async def fetch(self, request: WebFetchRequest) -> WebFetchResult:
        self.counters.increment("requests")
        self._validate_capabilities(request)
        fixture = self._fetches.get(request.url)
        if fixture is None:
            self.counters.increment("failures")
            raise FixtureNotFoundError(f"no web fixture for URL {request.url!r}")
        final_url = fixture.final_url or request.url
        redirect_targets = (*fixture.redirect_chain,)
        if not redirect_targets or redirect_targets[-1] != final_url:
            redirect_targets = (*redirect_targets, final_url)
        if final_url == request.url and redirect_targets == (request.url,):
            redirect_targets = ()
        admit_redirect_chain(
            request.url,
            redirect_targets,
            provenance=request.provenance,
            offline=True,
            resolver=self._resolver,
            maximum_redirects=self._maximum_redirects,
        )
        self.counters.increment("fixture_calls")
        return WebFetchResult(
            request_id=request.request_id,
            final_url=final_url,
            status_code=fixture.status_code,
            body_text=fixture.body_text,
            content_sha256=hashlib.sha256(fixture.body_text.encode()).hexdigest(),
            retrieved_at=fixture.retrieved_at,
            redirect_chain=fixture.redirect_chain,
        )

    async def search(self, request: WebSearchRequest) -> WebSearchResult:
        self.counters.increment("requests")
        self._validate_capabilities(request)
        fixture = self._searches.get(request.query)
        if fixture is None:
            self.counters.increment("failures")
            raise FixtureNotFoundError(f"no web search fixture for query {request.query!r}")
        self.counters.increment("fixture_calls")
        return WebSearchResult(
            request_id=request.request_id,
            hits=fixture.hits[: request.maximum_results],
            retrieved_at=fixture.retrieved_at,
        )
