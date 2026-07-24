from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol, TypeVar

from pydantic import BaseModel

from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import ModelRequest, ModelResult, ModelUsage
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.counters import GatewayCounters
from nope.providers.errors import (
    GatewayCapabilityError,
    GatewayRequestError,
    ProviderFailureError,
    ProviderTimeoutError,
)
from nope.providers.model.cache import InMemoryModelCache, cache_key
from nope.providers.model.common import (
    content_hash,
    validate_model_request,
    validate_structured_output,
)
from nope.security.network_guard import (
    DestinationAdmission,
    HostResolver,
    revalidate_connection,
)

T = TypeVar("T", bound=BaseModel)


class AzureTransportFailure(RuntimeError):
    """Expected failure emitted by an injected Azure-compatible transport."""


@dataclass(frozen=True, slots=True)
class AzureTransportResponse:
    payload: object
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: Decimal
    peer_ip: str


class AzureCompatibleTransport(Protocol):
    """Dependency-free transport seam; SDK code can implement this out of tree."""

    async def complete_structured(
        self,
        *,
        endpoint_url: str,
        deployment: str,
        api_version: str,
        prompt: str,
        response_schema: dict[str, object],
        admitted_ips: frozenset[str],
    ) -> AzureTransportResponse: ...

    async def complete_web_search(
        self,
        *,
        endpoint_url: str,
        deployment: str,
        api_version: str,
        prompt: str,
        response_schema: dict[str, object],
        admitted_ips: frozenset[str],
    ) -> AzureTransportResponse: ...


class AzureCompatibleModelGateway:
    """Explicitly injected, non-default paid model boundary.

    Construction performs no SDK import, credential lookup, DNS query, or network
    call. The lead/runtime must resolve capabilities and admit the endpoint first.
    """

    def __init__(
        self,
        *,
        capabilities: RuntimeCapabilities,
        endpoint: DestinationAdmission,
        deployment: str,
        api_version: str,
        transport: AzureCompatibleTransport,
        resolver: HostResolver,
        timeout_seconds: float = 30.0,
        cache: InMemoryModelCache | None = None,
        counters: GatewayCounters | None = None,
    ) -> None:
        if capabilities.mode is RuntimeMode.OFFLINE_FIXTURE:
            raise GatewayCapabilityError("Azure-compatible provider is forbidden in offline mode")
        if not capabilities.external_network_allowed or not capabilities.paid_ai_allowed:
            raise GatewayCapabilityError("Azure-compatible provider requires network and paid AI")
        if endpoint.offline:
            raise GatewayCapabilityError("Azure-compatible provider requires an external endpoint")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._capabilities = capabilities
        self._endpoint = endpoint
        self._deployment = deployment
        self._api_version = api_version
        self._transport = transport
        self._resolver = resolver
        self._timeout_seconds = timeout_seconds
        self._cache = cache or InMemoryModelCache()
        self.counters = counters or GatewayCounters()

    def with_capabilities(self, capabilities: RuntimeCapabilities) -> AzureCompatibleModelGateway:
        """Return the same admitted provider boundary with a new runtime capability token."""

        return AzureCompatibleModelGateway(
            capabilities=capabilities,
            endpoint=self._endpoint,
            deployment=self._deployment,
            api_version=self._api_version,
            transport=self._transport,
            resolver=self._resolver,
            timeout_seconds=self._timeout_seconds,
            cache=self._cache,
            counters=self.counters,
        )

    async def generate_structured(
        self,
        request: ModelRequest,
        response_model: type[T],
    ) -> ModelResult[T]:
        self.counters.increment("requests")
        validate_model_request(request)
        if request.capabilities != self._capabilities:
            self.counters.increment("failures")
            raise GatewayRequestError("request capabilities differ from provider construction")

        key = cache_key(request.prompt_sha256, response_model)
        cached = self._cache.get(key, response_model)
        if cached is not None:
            self.counters.increment("cache_hits")
            return cached

        self.counters.increment("paid_calls")
        self.counters.increment("external_calls")
        try:
            async with asyncio.timeout(self._timeout_seconds):
                transport_result = await self._transport.complete_structured(
                    endpoint_url=self._endpoint.url,
                    deployment=self._deployment,
                    api_version=self._api_version,
                    prompt=request.prompt,
                    response_schema=response_model.model_json_schema(),
                    admitted_ips=self._endpoint.resolved_ips,
                )
        except TimeoutError as error:
            self.counters.increment("failures")
            raise ProviderTimeoutError("Azure-compatible model call timed out") from error
        except AzureTransportFailure as error:
            self.counters.increment("failures")
            raise ProviderFailureError(f"Azure-compatible transport failed: {error}") from error

        revalidate_connection(
            self._endpoint,
            resolver=self._resolver,
            peer_ip=transport_result.peer_ip,
        )
        data = validate_structured_output(transport_result.payload, response_model)
        usage = ModelUsage(
            input_tokens=transport_result.input_tokens,
            output_tokens=transport_result.output_tokens,
            estimated_cost_usd=transport_result.estimated_cost_usd,
        )
        result = ModelResult[T](
            data=data,
            provider="azure_compatible",
            deployment=self._deployment,
            response_sha256=content_hash(data),
            usage=usage,
            cached=False,
        )
        self._cache.put(key, result)
        return result

    async def search_web(self, request: ModelRequest, response_model: type[T]) -> ModelResult[T]:
        """Run Azure-grounded web search while retaining the model capability boundary."""

        self.counters.increment("requests")
        validate_model_request(request)
        if request.capabilities != self._capabilities:
            self.counters.increment("failures")
            raise GatewayRequestError("request capabilities differ from provider construction")
        self.counters.increment("paid_calls")
        self.counters.increment("external_calls")
        try:
            async with asyncio.timeout(self._timeout_seconds):
                transport_result = await self._transport.complete_web_search(
                    endpoint_url=self._endpoint.url,
                    deployment=self._deployment,
                    api_version=self._api_version,
                    prompt=request.prompt,
                    response_schema=response_model.model_json_schema(),
                    admitted_ips=self._endpoint.resolved_ips,
                )
        except TimeoutError as error:
            self.counters.increment("failures")
            raise ProviderTimeoutError("Azure web search timed out") from error
        except AzureTransportFailure as error:
            self.counters.increment("failures")
            raise ProviderFailureError("Azure web search transport failed") from error
        revalidate_connection(
            self._endpoint,
            resolver=self._resolver,
            peer_ip=transport_result.peer_ip,
        )
        data = validate_structured_output(transport_result.payload, response_model)
        return ModelResult[T](
            data=data,
            provider="azure_compatible_web_search",
            deployment=self._deployment,
            response_sha256=content_hash(data),
            usage=ModelUsage(
                input_tokens=transport_result.input_tokens,
                output_tokens=transport_result.output_tokens,
                estimated_cost_usd=transport_result.estimated_cost_usd,
            ),
            cached=False,
        )
