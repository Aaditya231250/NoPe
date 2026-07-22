from __future__ import annotations

import hashlib

import pytest

from nope.contracts.base import ContractModel
from nope.contracts.enums import RuntimeMode
from nope.contracts.gateway import ModelRequest
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.errors import ModelOutputValidationError
from nope.providers.model.audit import AuditedModelGateway, InMemoryModelCallAuditSink
from nope.providers.model.mock import MockModelGateway

pytestmark = pytest.mark.offline


class Output(ContractModel):
    value: str


def request(call_id: str) -> ModelRequest:
    prompt = f"prompt:{call_id}"
    return ModelRequest(
        call_id=call_id,
        run_id="run-1",
        reason="writing",
        prompt=prompt,
        prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
        related_job_id="job-1",
        related_application_id="application-1",
        capabilities=RuntimeCapabilities(
            run_id="run-1",
            mode=RuntimeMode.OFFLINE_FIXTURE,
            release_id=None,
            external_network_allowed=False,
            paid_ai_allowed=False,
            submission_allowed=False,
            attended=False,
        ),
    )


@pytest.mark.asyncio
async def test_audit_decorator_records_success_and_typed_failure() -> None:
    sink = InMemoryModelCallAuditSink()
    gateway = AuditedModelGateway(
        MockModelGateway(
            {
                "success": {"value": "ok"},
                "malformed": {"unexpected": "value"},
            }
        ),
        sink,
    )

    await gateway.generate_structured(request("success"), Output)
    with pytest.raises(ModelOutputValidationError):
        await gateway.generate_structured(request("malformed"), Output)

    records = sink.records()
    assert len(records) == 2
    assert records[0].succeeded is True
    assert records[0].provider == "mock"
    assert records[0].usage is not None
    assert records[1].succeeded is False
    assert records[1].error_code == "ModelOutputValidationError"
