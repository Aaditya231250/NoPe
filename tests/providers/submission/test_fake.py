from __future__ import annotations

from datetime import UTC, datetime

import pytest

from nope.contracts.enums import RuntimeMode, SubmissionOutcome
from nope.contracts.runtime import (
    RuntimeCapabilities,
    SubmissionCommand,
    SubmissionResult,
)
from nope.providers.errors import (
    FixtureNotFoundError,
    GatewayCapabilityError,
    GatewayRequestError,
)
from nope.providers.submission import FakeSubmissionGateway

pytestmark = pytest.mark.offline

SHA_A = "a" * 64
SHA_B = "b" * 64
NOW = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)


def capabilities(mode: RuntimeMode = RuntimeMode.OFFLINE_FIXTURE) -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="run-1",
        mode=mode,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


def command(
    *,
    attempt_id: str = "attempt-1",
    application_id: str = "application-1",
    runtime_capabilities: RuntimeCapabilities | None = None,
    idempotency_key: str = SHA_A,
) -> SubmissionCommand:
    return SubmissionCommand(
        application_id=application_id,
        attempt_id=attempt_id,
        idempotency_key=idempotency_key,
        release_sha256=SHA_B,
        resume_sha256=SHA_A,
        expected_form_signature=SHA_B,
        capabilities=runtime_capabilities or capabilities(),
    )


def confirmed_result() -> SubmissionResult:
    return SubmissionResult(
        application_id="application-1",
        attempt_id="attempt-1",
        outcome=SubmissionOutcome.CONFIRMED,
        side_effect_may_have_occurred=True,
        provider_submission_id="fixture-submission-1",
        confirmation_evidence_ids=("fixture-confirmation-1",),
        response_fingerprint=SHA_A,
        completed_at=NOW,
        diagnostic="simulated fixture submission",
    )


@pytest.mark.asyncio
async def test_fake_submission_is_deterministic_and_locally_idempotent() -> None:
    gateway = FakeSubmissionGateway({"attempt-1": confirmed_result()})
    fixture_command = command()

    first = await gateway.submit(fixture_command)
    second = await gateway.submit(fixture_command)

    assert first == second == confirmed_result()
    counters = gateway.counters.snapshot()
    assert counters.requests == 2
    assert counters.fixture_calls == 1
    assert counters.cache_hits == 1
    assert counters.external_calls == 0


@pytest.mark.asyncio
async def test_fake_submission_rejects_non_offline_capability_before_fixture_use() -> None:
    gateway = FakeSubmissionGateway({"attempt-1": confirmed_result()})

    with pytest.raises(GatewayCapabilityError, match="restricted to offline"):
        await gateway.submit(
            command(runtime_capabilities=capabilities(RuntimeMode.SHADOW))
        )

    counters = gateway.counters.snapshot()
    assert counters.fixture_calls == 0
    assert counters.failures == 1


@pytest.mark.asyncio
async def test_fake_submission_requires_an_exact_fixture_identity() -> None:
    mismatched = confirmed_result().model_copy(update={"application_id": "other"})
    gateway = FakeSubmissionGateway({"attempt-1": mismatched})

    with pytest.raises(GatewayRequestError, match="identity"):
        await gateway.submit(command())


@pytest.mark.asyncio
async def test_fake_submission_missing_fixture_is_typed_failure() -> None:
    gateway = FakeSubmissionGateway({})

    with pytest.raises(FixtureNotFoundError, match="attempt-missing"):
        await gateway.submit(command(attempt_id="attempt-missing"))


@pytest.mark.asyncio
async def test_attempt_id_cannot_be_reused_for_a_different_command() -> None:
    gateway = FakeSubmissionGateway({"attempt-1": confirmed_result()})
    await gateway.submit(command())

    with pytest.raises(GatewayRequestError, match="reused"):
        await gateway.submit(command(idempotency_key="c" * 64))
