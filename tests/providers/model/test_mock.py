from __future__ import annotations

import hashlib

import pytest
from pydantic import Field

from nope.contracts.base import ContractModel
from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import ModelRequest
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.errors import (
    GatewayCapabilityError,
    GatewayRequestError,
    ModelOutputValidationError,
    ProviderFailureError,
    ProviderTimeoutError,
)
from nope.providers.model.mock import MockFailure, MockModelGateway

pytestmark = pytest.mark.offline


class ExampleOutput(ContractModel):
    answer: str
    confidence: float = Field(ge=0, le=1)


class TupleOutput(ContractModel):
    reasons: tuple[str, ...]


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


def request(call_id: str = "call-1", prompt: str = "Return a fixture") -> ModelRequest:
    return ModelRequest(
        call_id=call_id,
        run_id="run-1",
        reason="offline-test",
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        capabilities=capabilities(),
    )


@pytest.mark.asyncio
async def test_mock_validates_and_caches_by_prompt_and_output_contract() -> None:
    gateway = MockModelGateway(
        {
            "call-1": {"answer": "deterministic", "confidence": 0.9},
            "call-2": {"answer": "must not replace cache", "confidence": 0.2},
        }
    )

    first = await gateway.generate_structured(request(), ExampleOutput)
    second = await gateway.generate_structured(request("call-2"), ExampleOutput)

    assert first.data.answer == "deterministic"
    assert second.data == first.data
    assert first.cached is False
    assert second.cached is True
    assert first.response_sha256 == second.response_sha256
    assert first.usage.estimated_cost_usd == 0
    counters = gateway.counters.snapshot()
    assert counters.requests == 2
    assert counters.fixture_calls == 1
    assert counters.cache_hits == 1
    assert counters.external_calls == 0
    assert counters.paid_calls == 0


@pytest.mark.asyncio
async def test_json_array_populates_strict_tuple_contract() -> None:
    gateway = MockModelGateway({"call-1": {"reasons": ["one", "two"]}})

    result = await gateway.generate_structured(request(), TupleOutput)

    assert result.data.reasons == ("one", "two")


@pytest.mark.asyncio
async def test_malformed_model_output_is_a_typed_failure() -> None:
    gateway = MockModelGateway(
        {"call-1": {"answer": "missing confidence", "invented": True}}
    )

    with pytest.raises(ModelOutputValidationError, match="2 validation error"):
        await gateway.generate_structured(request(), ExampleOutput)

    assert gateway.counters.snapshot().failures == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (MockFailure.PROVIDER, ProviderFailureError),
        (MockFailure.TIMEOUT, ProviderTimeoutError),
    ],
)
async def test_mock_can_simulate_provider_failure_and_timeout(
    failure: MockFailure,
    expected: type[Exception],
) -> None:
    gateway = MockModelGateway({}, failures={"call-1": failure})

    with pytest.raises(expected):
        await gateway.generate_structured(request(), ExampleOutput)
    counters = gateway.counters.snapshot()
    assert counters.failures == 1
    assert counters.external_calls == 0
    assert counters.paid_calls == 0


@pytest.mark.asyncio
async def test_prompt_hash_mismatch_fails_before_fixture_use() -> None:
    invalid = request().model_copy(update={"prompt_sha256": "0" * 64})
    gateway = MockModelGateway({"call-1": {"answer": "x", "confidence": 0.9}})

    with pytest.raises(GatewayRequestError, match="prompt_sha256"):
        await gateway.generate_structured(invalid, ExampleOutput)
    assert gateway.counters.snapshot().fixture_calls == 0


@pytest.mark.asyncio
async def test_mock_refuses_non_offline_capability() -> None:
    shadow = capabilities().model_copy(
        update={"mode": RuntimeMode.SHADOW, "external_network_allowed": True}
    )
    invalid = request().model_copy(update={"capabilities": shadow})
    gateway = MockModelGateway({"call-1": {"answer": "x", "confidence": 0.9}})

    with pytest.raises(GatewayCapabilityError, match="offline_fixture"):
        await gateway.generate_structured(invalid, ExampleOutput)
