from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import TypeVar

from pydantic import BaseModel

from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import ModelRequest, ModelResult, ModelUsage
from nope.providers.counters import GatewayCounters
from nope.providers.errors import (
    FixtureNotFoundError,
    GatewayCapabilityError,
    ModelOutputValidationError,
    ProviderFailureError,
    ProviderTimeoutError,
)
from nope.providers.model.cache import InMemoryModelCache, cache_key
from nope.providers.model.common import (
    approximate_tokens,
    content_hash,
    validate_model_request,
    validate_structured_output,
)

T = TypeVar("T", bound=BaseModel)


class MockFailure(StrEnum):
    PROVIDER = "provider"
    TIMEOUT = "timeout"


class MockModelGateway:
    """Deterministic typed model gateway with no provider or network dependency."""

    def __init__(
        self,
        fixtures: dict[str, object],
        *,
        failures: dict[str, MockFailure] | None = None,
        cache: InMemoryModelCache | None = None,
        counters: GatewayCounters | None = None,
        deployment: str = "fixture-v1",
    ) -> None:
        self._fixtures = dict(fixtures)
        self._failures = dict(failures or {})
        self._cache = cache or InMemoryModelCache()
        self.counters = counters or GatewayCounters()
        self._deployment = deployment

    async def generate_structured(
        self,
        request: ModelRequest,
        response_model: type[T],
    ) -> ModelResult[T]:
        self.counters.increment("requests")
        validate_model_request(request)
        if request.capabilities.mode is not RuntimeMode.OFFLINE_FIXTURE:
            self.counters.increment("failures")
            raise GatewayCapabilityError("mock provider is restricted to offline_fixture mode")
        if request.capabilities.paid_ai_allowed or request.capabilities.external_network_allowed:
            self.counters.increment("failures")
            raise GatewayCapabilityError("mock provider received external side-effect capabilities")

        key = cache_key(request.prompt_sha256, response_model)
        cached = self._cache.get(key, response_model)
        if cached is not None:
            self.counters.increment("cache_hits")
            return cached

        failure = self._failures.get(request.call_id)
        if failure is MockFailure.TIMEOUT:
            self.counters.increment("failures")
            raise ProviderTimeoutError("deterministic mock timeout")
        if failure is MockFailure.PROVIDER:
            self.counters.increment("failures")
            raise ProviderFailureError("deterministic mock provider failure")

        if request.call_id not in self._fixtures:
            self.counters.increment("failures")
            raise FixtureNotFoundError(f"no model fixture for call_id {request.call_id!r}")
        self.counters.increment("fixture_calls")
        try:
            data = validate_structured_output(self._fixtures[request.call_id], response_model)
        except ModelOutputValidationError:
            self.counters.increment("failures")
            raise
        usage = ModelUsage(
            input_tokens=approximate_tokens(request.prompt),
            output_tokens=approximate_tokens(data.model_dump_json()),
            estimated_cost_usd=Decimal("0"),
        )
        result = ModelResult[T](
            data=data,
            provider="mock",
            deployment=self._deployment,
            response_sha256=content_hash(data),
            usage=usage,
            cached=False,
        )
        self._cache.put(key, result)
        return result
