from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from pydantic import Field

from nope.contracts.base import ContractModel
from nope.contracts.gateway import (
    ModelRequest,
    WebFetchRequest,
    WebFetchResult,
    WebSearchHit,
    WebSearchRequest,
    WebSearchResult,
)
from nope.providers.errors import GatewayRequestError
from nope.providers.model.azure import AzureCompatibleModelGateway


class _GroundedHit(ContractModel):
    title: str
    url: str
    snippet: str


class _GroundedHits(ContractModel):
    hits: tuple[_GroundedHit, ...] = Field(max_length=20)


class AzureGroundedWebGateway:
    """WebGateway search implementation backed by Azure Responses web_search."""

    def __init__(self, model_gateway: AzureCompatibleModelGateway) -> None:
        self._model_gateway = model_gateway

    async def fetch(self, request: WebFetchRequest) -> WebFetchResult:
        del request
        raise GatewayRequestError("Azure grounded search does not provide raw page fetches")

    async def search(self, request: WebSearchRequest) -> WebSearchResult:
        prompt = (
            "Use web search and obey every role, level, location, company, recency, and host "
            "constraint in the query. Return only currently active direct public job application "
            "URLs on jobs.ashbyhq.com, job-boards.greenhouse.io, boards.greenhouse.io, or "
            "jobs.lever.co. Do not return LinkedIn, aggregators, board homepages, company career "
            "pages, expired jobs, or invented URLs. Use the destination's exact job title and a "
            "short evidence snippet with company, location, level, and freshness when available. "
            "Return fewer results instead of weakening a constraint or filling the quota. "
            f"Return at most {request.maximum_results} hits. Query: {request.query}"
        )
        result = await self._model_gateway.search_web(
            ModelRequest(
                call_id=request.request_id,
                run_id=request.capabilities.run_id,
                reason=request.purpose,
                prompt=prompt,
                prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                capabilities=request.capabilities,
            ),
            _GroundedHits,
        )
        return WebSearchResult(
            request_id=request.request_id,
            hits=tuple(
                WebSearchHit(
                    title=hit.title,
                    url=hit.url,
                    snippet=hit.snippet,
                    source_id=hashlib.sha256(hit.url.encode()).hexdigest(),
                )
                for hit in result.data.hits[: request.maximum_results]
            ),
            retrieved_at=datetime.now(UTC),
        )
