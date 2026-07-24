from __future__ import annotations

import ast
from pathlib import Path

import pytest

from nope.ats.models import SubmissionClickObservation
from nope.browser import (
    BrowserSafetyError,
    FakeSubmissionGateway,
    FrozenSubmissionPermit,
    PlaywrightSubmissionGateway,
    SubmissionGuardian,
)
from nope.browser.errors import SubmissionTransportError
from nope.contracts.enums import ATSKind, RuntimeMode, SubmissionOutcome

from .helpers import FixedClock, h, submission_command

pytestmark = pytest.mark.offline


class ClickTransport:
    def __init__(
        self,
        observation: SubmissionClickObservation | None = None,
        error: SubmissionTransportError | None = None,
    ) -> None:
        self._observation = observation
        self._error = error
        self.call_count = 0

    async def click_submit(self) -> SubmissionClickObservation:
        self.call_count += 1
        if self._error is not None:
            raise self._error
        if self._observation is None:
            raise AssertionError("missing test observation")
        return self._observation


def permit(ats_kind: ATSKind = ATSKind.ASHBY) -> FrozenSubmissionPermit:
    return FrozenSubmissionPermit(
        application_id="application-1",
        idempotency_key=h("idempotency"),
        release_sha256=h("release"),
        resume_sha256=h("resume"),
        form_signature=h("form"),
        ats_kind=ats_kind,
        policy_validated=True,
        all_required_fields_valid=True,
    )


@pytest.mark.asyncio
async def test_fake_submission_is_idempotent_and_never_counts_real_side_effect() -> None:
    gateway = FakeSubmissionGateway(clock=FixedClock())
    command = submission_command()
    guardian = SubmissionGuardian(permit=permit(), gateway=gateway, fake_submission=True)

    first = await guardian.submit(command)
    second = await guardian.submit(command)

    assert first == second
    assert first.outcome is SubmissionOutcome.CONFIRMED
    assert first.confirmation_evidence_ids
    assert gateway.call_count == 1
    assert gateway.fake_side_effect_count == 1
    assert gateway.real_side_effect_count == 0


@pytest.mark.asyncio
async def test_fake_gateway_deduplicates_repeated_direct_calls() -> None:
    gateway = FakeSubmissionGateway(clock=FixedClock())
    command = submission_command()
    first = await gateway.submit(command)
    second = await gateway.submit(command)
    assert first == second
    assert gateway.call_count == 2
    assert gateway.fake_side_effect_count == 1


@pytest.mark.asyncio
async def test_terminal_guardian_rejects_different_attempt_identity() -> None:
    gateway = FakeSubmissionGateway(clock=FixedClock())
    guardian = SubmissionGuardian(permit=permit(), gateway=gateway, fake_submission=True)
    await guardian.submit(submission_command())

    with pytest.raises(BrowserSafetyError) as caught:
        await guardian.submit(submission_command(attempt_id="attempt-2"))

    assert caught.value.code == "DUPLICATE_RISK_DETECTED"
    assert gateway.call_count == 1


@pytest.mark.asyncio
async def test_generic_ats_and_missing_capability_are_denied_before_gateway() -> None:
    gateway = FakeSubmissionGateway(clock=FixedClock())
    generic = SubmissionGuardian(
        permit=permit(ATSKind.GENERIC), gateway=gateway, fake_submission=True
    )
    with pytest.raises(BrowserSafetyError) as generic_error:
        await generic.submit(submission_command())
    assert generic_error.value.code == "GENERIC_ATS_SUBMIT_FORBIDDEN"
    assert gateway.call_count == 0

    real_guardian = SubmissionGuardian(permit=permit(), gateway=gateway, fake_submission=False)
    with pytest.raises(BrowserSafetyError) as capability_error:
        await real_guardian.submit(submission_command())
    assert capability_error.value.code == "CAPABILITY_DENIED"
    assert gateway.call_count == 0


@pytest.mark.asyncio
async def test_real_gateway_confirms_only_with_tied_receipt_evidence() -> None:
    transport = ClickTransport(
        SubmissionClickObservation(
            click_started=True,
            response_status=200,
            provider_submission_id="ats-123",
            confirmation_text="Application received",
            final_url="https://jobs.ashbyhq.com/acme/confirmation",
            response_body='{"status":"ok"}',
        )
    )
    gateway = PlaywrightSubmissionGateway(permit=permit(), transport=transport, clock=FixedClock())
    command = submission_command(mode=RuntimeMode.PILOT)

    result = await gateway.submit(command)

    assert result.outcome is SubmissionOutcome.CONFIRMED
    assert result.confirmation_evidence_ids
    assert result.provider_submission_id == "ats-123"
    assert transport.call_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "expected"),
    (
        (
            SubmissionTransportError("selector missing", click_started=False),
            SubmissionOutcome.FAILED_BEFORE_SIDE_EFFECT,
        ),
        (
            SubmissionTransportError("timeout after click", click_started=True),
            SubmissionOutcome.UNCERTAIN,
        ),
    ),
)
async def test_click_errors_are_classified_by_side_effect_boundary(
    error: SubmissionTransportError,
    expected: SubmissionOutcome,
) -> None:
    transport = ClickTransport(error=error)
    gateway = PlaywrightSubmissionGateway(permit=permit(), transport=transport, clock=FixedClock())
    command = submission_command(mode=RuntimeMode.PILOT)
    result = await gateway.submit(command)
    repeated = await gateway.submit(command)
    assert result.outcome is expected
    assert repeated == result
    assert result.side_effect_may_have_occurred is (expected is SubmissionOutcome.UNCERTAIN)
    assert transport.call_count == 1


@pytest.mark.asyncio
async def test_unconfirmed_started_click_is_terminal_uncertain_and_never_retried() -> None:
    transport = ClickTransport(
        SubmissionClickObservation(
            click_started=True,
            response_status=500,
            diagnostic="server disconnected after accepting POST",
        )
    )
    gateway = PlaywrightSubmissionGateway(permit=permit(), transport=transport, clock=FixedClock())
    command = submission_command(mode=RuntimeMode.PILOT)

    first = await gateway.submit(command)
    second = await gateway.submit(command)

    assert first == second
    assert first.outcome is SubmissionOutcome.UNCERTAIN
    assert first.side_effect_may_have_occurred is True
    assert transport.call_count == 1


@pytest.mark.asyncio
async def test_explicit_ashby_spam_rejection_is_terminal_failed_not_uncertain() -> None:
    transport = ClickTransport(
        SubmissionClickObservation(
            click_started=True,
            confirmation_text=(
                "We couldn't submit your application. Your application submission was "
                "flagged as possible spam."
            ),
            final_url="https://jobs.ashbyhq.com/acme/job/application",
        )
    )
    gateway = PlaywrightSubmissionGateway(permit=permit(), transport=transport, clock=FixedClock())
    command = submission_command(mode=RuntimeMode.PILOT)

    first = await gateway.submit(command)
    repeated = await gateway.submit(command)

    assert first == repeated
    assert first.outcome is SubmissionOutcome.DENIED
    assert first.side_effect_may_have_occurred is True
    assert first.diagnostic == "ATS explicitly rejected the submitted application"
    assert transport.call_count == 1


@pytest.mark.asyncio
async def test_real_terminal_gateway_rejects_different_attempt_identity() -> None:
    transport = ClickTransport(
        SubmissionClickObservation(
            click_started=True,
            response_status=500,
            diagnostic="unknown after click",
        )
    )
    gateway = PlaywrightSubmissionGateway(permit=permit(), transport=transport, clock=FixedClock())
    await gateway.submit(submission_command(mode=RuntimeMode.PILOT))

    with pytest.raises(BrowserSafetyError) as caught:
        await gateway.submit(submission_command(mode=RuntimeMode.PILOT, attempt_id="attempt-2"))
    assert caught.value.code == "DUPLICATE_RISK_DETECTED"
    assert transport.call_count == 1


@pytest.mark.asyncio
async def test_success_status_without_receipt_marker_is_uncertain() -> None:
    transport = ClickTransport(
        SubmissionClickObservation(
            click_started=True,
            response_status=200,
            response_body="generic HTML",
        )
    )
    gateway = PlaywrightSubmissionGateway(permit=permit(), transport=transport, clock=FixedClock())
    result = await gateway.submit(submission_command(mode=RuntimeMode.PILOT))
    assert result.outcome is SubmissionOutcome.UNCERTAIN
    assert result.confirmation_evidence_ids == ()


def test_browser_and_ats_paths_have_no_model_gateway_or_linkedin_automation() -> None:
    root = Path(__file__).parents[2] / "src" / "nope"
    prohibited_imports: list[str] = []
    prohibited_linkedin_actions: list[str] = []
    for directory in (root / "browser", root / "ats"):
        for path in directory.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module in {"nope.ports.model", "nope.providers.model"}:
                        prohibited_imports.append(str(path))
                if isinstance(node, ast.Import):
                    if any(
                        alias.name.startswith("nope.providers.model") for alias in node.names
                    ):
                        prohibited_imports.append(str(path))
            lowered = source.casefold()
            if "linkedin.com" in lowered or "click_linkedin" in lowered:
                prohibited_linkedin_actions.append(str(path))
    assert prohibited_imports == []
    assert prohibited_linkedin_actions == []
