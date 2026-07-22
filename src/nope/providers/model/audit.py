from __future__ import annotations

from threading import Lock
from typing import Protocol, TypeVar

from pydantic import BaseModel, model_validator

from nope.contracts.base import ContractModel, Sha256
from nope.contracts.gateway import ModelRequest, ModelResult, ModelUsage
from nope.ports.model import ModelGateway
from nope.providers.errors import GatewayError

T = TypeVar("T", bound=BaseModel)


class ModelCallAuditRecord(ContractModel):
    call_id: str
    run_id: str
    reason: str
    prompt_sha256: Sha256
    related_job_id: str | None
    related_application_id: str | None
    provider: str | None
    deployment: str | None
    response_sha256: Sha256 | None
    usage: ModelUsage | None
    cached: bool
    succeeded: bool
    error_code: str | None

    @model_validator(mode="after")
    def validate_success_shape(self) -> ModelCallAuditRecord:
        if self.succeeded:
            if self.provider is None or self.deployment is None or self.usage is None:
                raise ValueError("successful model audit requires provider, deployment, and usage")
            if self.response_sha256 is None or self.error_code is not None:
                raise ValueError("successful model audit requires a response hash and no error")
        elif self.error_code is None:
            raise ValueError("failed model audit requires an error code")
        return self


class ModelCallAuditSink(Protocol):
    def record(self, record: ModelCallAuditRecord) -> None: ...


class InMemoryModelCallAuditSink:
    """Thread-safe sink used in tests and as the persistence adapter contract fixture."""

    def __init__(self) -> None:
        self._records: list[ModelCallAuditRecord] = []
        self._lock = Lock()

    def record(self, record: ModelCallAuditRecord) -> None:
        with self._lock:
            self._records.append(record)

    def records(self) -> tuple[ModelCallAuditRecord, ...]:
        with self._lock:
            return tuple(self._records)


class AuditedModelGateway:
    """ModelGateway decorator that makes successful and typed failed calls observable."""

    def __init__(self, gateway: ModelGateway, sink: ModelCallAuditSink) -> None:
        self._gateway = gateway
        self._sink = sink

    async def generate_structured(
        self,
        request: ModelRequest,
        response_model: type[T],
    ) -> ModelResult[T]:
        try:
            result = await self._gateway.generate_structured(request, response_model)
        except GatewayError as error:
            self._sink.record(_failure_record(request, error))
            raise
        self._sink.record(_success_record(request, result))
        return result


def _success_record[T: BaseModel](
    request: ModelRequest,
    result: ModelResult[T],
) -> ModelCallAuditRecord:
    return ModelCallAuditRecord(
        call_id=request.call_id,
        run_id=request.run_id,
        reason=request.reason,
        prompt_sha256=request.prompt_sha256,
        related_job_id=request.related_job_id,
        related_application_id=request.related_application_id,
        provider=result.provider,
        deployment=result.deployment,
        response_sha256=result.response_sha256,
        usage=result.usage,
        cached=result.cached,
        succeeded=True,
        error_code=None,
    )


def _failure_record(request: ModelRequest, error: GatewayError) -> ModelCallAuditRecord:
    return ModelCallAuditRecord(
        call_id=request.call_id,
        run_id=request.run_id,
        reason=request.reason,
        prompt_sha256=request.prompt_sha256,
        related_job_id=request.related_job_id,
        related_application_id=request.related_application_id,
        provider=None,
        deployment=None,
        response_sha256=None,
        usage=None,
        cached=False,
        succeeded=False,
        error_code=type(error).__name__,
    )
