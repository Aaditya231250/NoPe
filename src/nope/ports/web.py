from __future__ import annotations

from typing import Protocol

from nope.contracts.gateway import (
    WebFetchRequest,
    WebFetchResult,
    WebSearchRequest,
    WebSearchResult,
)


class WebGateway(Protocol):
    async def fetch(self, request: WebFetchRequest) -> WebFetchResult: ...

    async def search(self, request: WebSearchRequest) -> WebSearchResult: ...

