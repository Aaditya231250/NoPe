from __future__ import annotations

import asyncio
import hashlib
import os
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Annotated, cast

import typer

from nope.cli._output import emit_json, fail
from nope.config.loader import ConfigurationLoadError, load_settings
from nope.contracts.base import ContractModel
from nope.contracts.gateway import DestinationProvenance, ModelRequest, ModelResult
from nope.contracts.runtime import RuntimeCapabilities
from nope.providers.errors import GatewayError
from nope.providers.model import (
    AuditedModelGateway,
    AzureCompatibleModelGateway,
    AzureResponsesTransport,
    InMemoryModelCallAuditSink,
    PinnedHttpsJsonClient,
)
from nope.providers.model.azure_responses import ReasoningEffort
from nope.security.network_guard import (
    SystemHostResolver,
    UnsafeDestinationError,
    admit_destination,
)

model_app = typer.Typer(no_args_is_help=True, help="Run explicit, non-submitting model checks.")
_REASONING_EFFORTS = frozenset({"none", "low", "medium", "high", "xhigh", "max"})


class _SmokeOutput(ContractModel):
    ok: bool
    label: str


@model_app.command("smoke")
def smoke_model(
    endpoint: Annotated[str, typer.Option("--endpoint", help="Exact Azure /responses URL.")],
    deployment: Annotated[str, typer.Option("--deployment", help="Azure deployment name.")],
    config: Annotated[
        Path,
        typer.Option("--config", exists=True, dir_okay=False, help="Explicit shadow config."),
    ],
    concurrency: Annotated[int, typer.Option("--concurrency", min=1, max=6)] = 1,
    reasoning_effort: Annotated[str, typer.Option("--reasoning-effort")] = "none",
    input_cost_per_million_usd: Annotated[
        str, typer.Option("--input-cost-per-million-usd")
    ] = "0",
    output_cost_per_million_usd: Annotated[
        str, typer.Option("--output-cost-per-million-usd")
    ] = "0",
    execute_paid_call: Annotated[
        bool,
        typer.Option(
            "--execute-paid-call",
            help="Acknowledge that this command performs a paid external model call.",
        ),
    ] = False,
) -> None:
    """Send one to six tiny structured probes; never browse or submit applications."""

    if not execute_paid_call:
        fail("paid smoke requires the explicit --execute-paid-call acknowledgement", code=2)
    api_key = os.environ.get("AZURE_OPENAI_API_KEY", "")
    if not api_key.strip():
        fail("AZURE_OPENAI_API_KEY is not set", code=2)
    if reasoning_effort not in _REASONING_EFFORTS:
        fail("unsupported reasoning effort", code=2)
    try:
        input_price = _parse_price(input_cost_per_million_usd)
        output_price = _parse_price(output_cost_per_million_usd)
        settings = load_settings(config)
        safety = settings.safety()
        if not (
            safety.app_mode == "shadow"
            and safety.model_provider == "azure"
            and safety.web_provider == "fixture"
            and safety.external_network_enabled
            and not safety.submission_enabled
        ):
            fail(
                "model smoke requires shadow/azure/fixture/network-enabled/submit-disabled config",
                code=2,
            )
        run_id = f"azure-smoke-{uuid.uuid4().hex}"
        capabilities = settings.capabilities(run_id=run_id, release=None, attended=False)
        resolver = SystemHostResolver()
        admission = admit_destination(
            endpoint,
            provenance=DestinationProvenance(kind="operator_seed", source_id="azure-smoke"),
            offline=False,
            resolver=resolver,
        )
        transport = AzureResponsesTransport(
            api_key=api_key,
            reasoning_effort=cast(ReasoningEffort, reasoning_effort),
            input_cost_per_million_usd=input_price,
            output_cost_per_million_usd=output_price,
            maximum_output_tokens=100,
            client=PinnedHttpsJsonClient(timeout_seconds=45.0),
        )
        gateway = AzureCompatibleModelGateway(
            capabilities=capabilities,
            endpoint=admission,
            deployment=deployment,
            api_version="v1",
            transport=transport,
            resolver=resolver,
            timeout_seconds=50.0,
        )
        audit = InMemoryModelCallAuditSink()
        audited = AuditedModelGateway(gateway, audit)
        started = time.monotonic()
        results = asyncio.run(
            _run_probes(
                gateway=audited,
                run_id=run_id,
                capabilities=capabilities,
                count=concurrency,
            )
        )
        elapsed_ms = round((time.monotonic() - started) * 1_000)
    except ConfigurationLoadError:
        fail("Azure model smoke configuration was rejected")
    except (GatewayError, UnsafeDestinationError, OSError, ValueError):
        fail("Azure model smoke failed without enabling submission")

    total_input_tokens = sum(result.usage.input_tokens for result in results)
    total_output_tokens = sum(result.usage.output_tokens for result in results)
    total_cost = sum((result.usage.estimated_cost_usd for result in results), Decimal(0))
    emit_json(
        {
            "audit_records": len(audit.records()),
            "concurrency": concurrency,
            "deployment": deployment,
            "elapsed_ms": elapsed_ms,
            "external_calls": gateway.counters.snapshot().external_calls,
            "paid_calls": gateway.counters.snapshot().paid_calls,
            "pricing_configured": bool(
                input_price or output_price
            ),
            "probe_count": len(results),
            "submission_enabled": False,
            "total_estimated_cost_usd": str(total_cost),
            "total_input_tokens": total_input_tokens,
            "total_output_tokens": total_output_tokens,
        }
    )


async def _run_probes(
    *,
    gateway: AuditedModelGateway,
    run_id: str,
    capabilities: RuntimeCapabilities,
    count: int,
) -> tuple[ModelResult[_SmokeOutput], ...]:
    async def run_one(index: int) -> ModelResult[_SmokeOutput]:
        label = f"probe-{index}"
        prompt = (
            "Connectivity check. Return ok=true and label exactly "
            f"{label!r}. Do not add claims or explanations."
        )
        request = ModelRequest(
            call_id=f"{run_id}-{label}",
            run_id=run_id,
            reason="operator_authorized_azure_smoke",
            prompt=prompt,
            prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
            capabilities=capabilities,
        )
        result = await gateway.generate_structured(request, _SmokeOutput)
        if not result.data.ok or result.data.label != label:
            raise ValueError("model smoke response did not echo the requested probe")
        return result

    return tuple(await asyncio.gather(*(run_one(index) for index in range(count))))


def _parse_price(value: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except ArithmeticError as error:
        raise ValueError("model price must be a decimal") from error
    if not parsed.is_finite() or parsed < 0:
        raise ValueError("model price must be finite and non-negative")
    return parsed
