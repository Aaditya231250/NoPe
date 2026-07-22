from __future__ import annotations

from decimal import Decimal

import pytest

from nope.contracts.base import ContractModel
from nope.providers.model.azure import AzureTransportFailure
from nope.providers.model.azure_responses import (
    AzureResponsesTransport,
    JsonPostResponse,
)

pytestmark = pytest.mark.offline


class Output(ContractModel):
    ok: bool
    label: str


class RecordingClient:
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.calls: list[dict[str, object]] = []

    def post(self, **kwargs: object) -> JsonPostResponse:
        self.calls.append(kwargs)
        return JsonPostResponse(
            status_code=200,
            payload=self.payload,
            peer_ip="8.8.8.8",
        )


@pytest.mark.asyncio
async def test_responses_transport_builds_bounded_structured_request_and_usage() -> None:
    client = RecordingClient(
        {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": '{"ok":true,"label":"probe-0"}'}
                    ],
                }
            ],
            "usage": {"input_tokens": 100, "output_tokens": 10},
        }
    )
    transport = AzureResponsesTransport(
        api_key="test-secret",
        reasoning_effort="none",
        input_cost_per_million_usd=Decimal("5"),
        output_cost_per_million_usd=Decimal("30"),
        maximum_output_tokens=100,
        client=client,
    )

    result = await transport.complete_structured(
        endpoint_url="https://models.example.test/openai/v1/responses",
        deployment="gpt-deployment",
        api_version="v1",
        prompt="probe",
        response_schema=Output.model_json_schema(),
        admitted_ips=frozenset({"8.8.8.8"}),
    )

    assert result.payload == {"ok": True, "label": "probe-0"}
    assert result.input_tokens == 100
    assert result.output_tokens == 10
    assert result.estimated_cost_usd == Decimal("0.0008")
    assert len(client.calls) == 1
    request = client.calls[0]
    assert request["api_key"] == "test-secret"
    body = request["body"]
    assert isinstance(body, dict)
    assert body["model"] == "gpt-deployment"
    assert body["store"] is False
    assert body["reasoning"] == {"effort": "none"}
    assert body["max_output_tokens"] == 100
    assert body["text"] == {
        "format": {
            "type": "json_schema",
            "name": "nope_structured_output",
            "strict": True,
            "schema": Output.model_json_schema(),
        }
    }


@pytest.mark.asyncio
async def test_responses_transport_accepts_direct_output_text() -> None:
    client = RecordingClient(
        {
            "output_text": '{"ok":true,"label":"probe-1"}',
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
    )
    transport = AzureResponsesTransport(api_key="secret", client=client)

    result = await transport.complete_structured(
        endpoint_url="https://models.example.test/openai/v1/responses",
        deployment="deployment",
        api_version="",
        prompt="probe",
        response_schema=Output.model_json_schema(),
        admitted_ips=frozenset({"8.8.8.8"}),
    )

    assert result.payload == {"ok": True, "label": "probe-1"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("endpoint", "api_version", "message"),
    [
        ("https://models.example.test/openai/v1/chat/completions", "v1", "/responses"),
        ("https://models.example.test/openai/v1/responses", "2025-01-01", "v1 API"),
    ],
)
async def test_responses_transport_rejects_wrong_api_surface(
    endpoint: str,
    api_version: str,
    message: str,
) -> None:
    transport = AzureResponsesTransport(api_key="secret", client=RecordingClient({}))

    with pytest.raises(AzureTransportFailure, match=message):
        await transport.complete_structured(
            endpoint_url=endpoint,
            deployment="deployment",
            api_version=api_version,
            prompt="probe",
            response_schema=Output.model_json_schema(),
            admitted_ips=frozenset({"8.8.8.8"}),
        )


@pytest.mark.asyncio
async def test_responses_transport_rejects_missing_or_malformed_output() -> None:
    for payload in (
        {"output": [], "usage": {}},
        {"output_text": "not-json", "usage": {}},
        {"output_text": "{}", "usage": {"input_tokens": -1}},
    ):
        transport = AzureResponsesTransport(
            api_key="secret",
            client=RecordingClient(payload),
        )
        with pytest.raises(AzureTransportFailure):
            await transport.complete_structured(
                endpoint_url="https://models.example.test/openai/v1/responses",
                deployment="deployment",
                api_version="v1",
                prompt="probe",
                response_schema=Output.model_json_schema(),
                admitted_ips=frozenset({"8.8.8.8"}),
            )
