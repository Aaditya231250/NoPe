from __future__ import annotations

import asyncio
import hashlib
from decimal import Decimal

import pytest

from nope.contracts.base import ContractModel
from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import DestinationProvenance, ModelRequest
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.errors import (
    GatewayCapabilityError,
    ProviderFailureError,
    ProviderTimeoutError,
)
from nope.providers.model.azure import (
    AzureCompatibleModelGateway,
    AzureTransportFailure,
    AzureTransportResponse,
)
from nope.security.network_guard import DestinationAdmission

pytestmark = pytest.mark.offline


class Output(ContractModel):
    value: str


class StaticResolver:
    def __init__(self, *answers: str) -> None:
        self.answers = answers

    def resolve(self, hostname: str, port: int) -> tuple[str, ...]:
        del hostname, port
        return self.answers


class SuccessTransport:
    calls = 0

    async def complete_structured(self, **kwargs: object) -> AzureTransportResponse:
        assert kwargs["admitted_ips"] == frozenset({"8.8.8.8"})
        self.calls += 1
        return AzureTransportResponse(
            payload={"value": "ok"},
            input_tokens=4,
            output_tokens=2,
            estimated_cost_usd=Decimal("0.01"),
            peer_ip="8.8.8.8",
        )


class FailureTransport:
    async def complete_structured(self, **kwargs: object) -> AzureTransportResponse:
        del kwargs
        raise AzureTransportFailure("recorded failure")


class SlowTransport:
    async def complete_structured(self, **kwargs: object) -> AzureTransportResponse:
        del kwargs
        await asyncio.sleep(0.05)
        raise AssertionError("timeout should cancel this coroutine")


def shadow_capabilities(*, paid: bool = True) -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="run-1",
        mode=RuntimeMode.SHADOW,
        release_id="release-1",
        external_network_allowed=True,
        paid_ai_allowed=paid,
        submission_allowed=False,
        attended=False,
    )


def endpoint() -> DestinationAdmission:
    return DestinationAdmission(
        url="https://models.example.test/",
        hostname="models.example.test",
        port=443,
        resolved_ips=frozenset({"8.8.8.8"}),
        provenance=DestinationProvenance(kind="operator_seed", source_id="config"),
        offline=False,
    )


def request(capabilities: RuntimeCapabilities) -> ModelRequest:
    prompt = "structured response"
    return ModelRequest(
        call_id="call-1",
        run_id="run-1",
        reason="test",
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        capabilities=capabilities,
    )


def gateway(transport: object, *, timeout: float = 1.0) -> AzureCompatibleModelGateway:
    capabilities = shadow_capabilities()
    return AzureCompatibleModelGateway(
        capabilities=capabilities,
        endpoint=endpoint(),
        deployment="recorded-deployment",
        api_version="2025-01-01",
        transport=transport,  # type: ignore[arg-type]
        resolver=StaticResolver("8.8.8.8"),
        timeout_seconds=timeout,
    )


def test_paid_boundary_requires_explicit_capabilities_at_construction() -> None:
    with pytest.raises(GatewayCapabilityError, match="network and paid AI"):
        AzureCompatibleModelGateway(
            capabilities=shadow_capabilities(paid=False),
            endpoint=endpoint(),
            deployment="deployment",
            api_version="version",
            transport=SuccessTransport(),
            resolver=StaticResolver("8.8.8.8"),
        )


@pytest.mark.asyncio
async def test_injected_transport_is_validated_cached_and_counted() -> None:
    transport = SuccessTransport()
    model_gateway = gateway(transport)

    first = await model_gateway.generate_structured(
        request(shadow_capabilities()), Output
    )
    second = await model_gateway.generate_structured(
        request(shadow_capabilities()), Output
    )

    assert first.data.value == "ok"
    assert second.cached is True
    assert transport.calls == 1
    counters = model_gateway.counters.snapshot()
    assert counters.paid_calls == 1
    assert counters.external_calls == 1
    assert counters.cache_hits == 1


@pytest.mark.asyncio
async def test_injected_transport_failure_is_typed() -> None:
    model_gateway = gateway(FailureTransport())

    with pytest.raises(ProviderFailureError) as caught:
        await model_gateway.generate_structured(request(shadow_capabilities()), Output)
    assert isinstance(caught.value.__cause__, AzureTransportFailure)


@pytest.mark.asyncio
async def test_injected_transport_timeout_is_bounded_and_typed() -> None:
    model_gateway = gateway(SlowTransport(), timeout=0.001)

    with pytest.raises(ProviderTimeoutError):
        await model_gateway.generate_structured(request(shadow_capabilities()), Output)
    assert model_gateway.counters.snapshot().failures == 1

