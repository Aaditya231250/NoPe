from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import cast

import pytest

from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import ModelRequest, ModelResult, ModelUsage, WebSearchRequest
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.model.azure import AzureCompatibleModelGateway
from nope.providers.web.azure_grounded import AzureGroundedWebGateway

pytestmark = pytest.mark.offline


class _FakeModelGateway:
    request: ModelRequest | None = None

    async def search_web(self, request: ModelRequest, response_model: type[object]) -> object:
        self.request = request
        data = response_model.model_validate(  # type: ignore[attr-defined]
            {
                "hits": (
                    {
                        "title": "Backend Engineer",
                        "url": "https://jobs.ashbyhq.com/acme/role-1",
                        "snippet": "India, entry level, posted yesterday",
                    },
                )
            }
        )
        return ModelResult(
            data=data,
            provider="fixture",
            deployment="fixture",
            response_sha256=hashlib.sha256(b"fixture-response").hexdigest(),
            usage=ModelUsage(
                input_tokens=0,
                output_tokens=0,
                estimated_cost_usd=Decimal(0),
            ),
        )


@pytest.mark.asyncio
async def test_grounded_search_prompt_preserves_constraints_and_refuses_quota_filling() -> None:
    capabilities = RuntimeCapabilities(
        run_id="offline-grounded-test",
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=True,
    )
    model = _FakeModelGateway()
    gateway = AzureGroundedWebGateway(cast(AzureCompatibleModelGateway, model))

    result = await gateway.search(
        WebSearchRequest(
            request_id="request-1",
            query='Find "Backend Engineer" at "Acme" in India, entry level',
            purpose="campaign_job_discovery",
            capabilities=capabilities,
            maximum_results=5,
        )
    )

    assert len(result.hits) == 1
    assert model.request is not None
    assert "obey every role, level, location, company, recency, and host constraint" in (
        model.request.prompt
    )
    assert "Return fewer results instead of weakening a constraint" in model.request.prompt
    assert "LinkedIn" in model.request.prompt
    assert model.request.prompt.endswith(
        'Query: Find "Backend Engineer" at "Acme" in India, entry level'
    )
