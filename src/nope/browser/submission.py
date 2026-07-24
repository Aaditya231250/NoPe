from __future__ import annotations

import json
from typing import Protocol

from nope.browser.errors import BrowserSafetyError, SubmissionTransportError
from nope.browser.interfaces import SubmissionClickTransport
from nope.contracts.base import ContractModel, Sha256
from nope.contracts.enums import ATSKind, RuntimeMode, SubmissionOutcome
from nope.contracts.runtime import SubmissionCommand, SubmissionResult
from nope.ports.clock import Clock
from nope.ports.submission import SubmissionGateway
from nope.runtime.hashing import sha256_contract


class FrozenSubmissionPermit(ContractModel):
    application_id: str
    idempotency_key: Sha256
    release_sha256: Sha256
    resume_sha256: Sha256
    form_signature: Sha256
    ats_kind: ATSKind
    policy_validated: bool
    all_required_fields_valid: bool


class FixtureAwareSubmissionGateway(SubmissionGateway, Protocol):
    fixture_only: bool


class SubmissionGuardian:
    """Final synchronous gate; it has no model/research dependency or retry loop."""

    def __init__(
        self,
        *,
        permit: FrozenSubmissionPermit,
        gateway: SubmissionGateway,
        fake_submission: bool,
    ) -> None:
        self._permit = permit
        self._gateway = gateway
        self._fake_submission = fake_submission
        self._terminal_result: SubmissionResult | None = None
        self._terminal_command: SubmissionCommand | None = None

    async def submit(self, command: SubmissionCommand) -> SubmissionResult:
        self._validate(command)
        if self._terminal_result is not None:
            if command != self._terminal_command:
                raise BrowserSafetyError(
                    "DUPLICATE_RISK_DETECTED",
                    "terminal submission cannot be replayed with a different command",
                )
            return self._terminal_result
        result = await self._gateway.submit(command)
        if (
            result.application_id != command.application_id
            or result.attempt_id != command.attempt_id
        ):
            raise BrowserSafetyError(
                "SUBMISSION_RESULT_MISMATCH", "gateway result does not match the durable command"
            )
        self._terminal_result = result
        self._terminal_command = command
        return result

    def _validate(self, command: SubmissionCommand) -> None:
        permit = self._permit
        if permit.ats_kind in {ATSKind.GENERIC, ATSKind.UNKNOWN}:
            raise BrowserSafetyError(
                "GENERIC_ATS_SUBMIT_FORBIDDEN", "generic/unknown ATS cannot submit in V1"
            )
        if not permit.policy_validated:
            raise BrowserSafetyError("POLICY_NOT_VALIDATED", "policy gate has not passed")
        if not permit.all_required_fields_valid:
            raise BrowserSafetyError("FORM_INVALID", "required fields have not all validated")
        expected = (
            permit.application_id,
            permit.idempotency_key,
            permit.release_sha256,
            permit.resume_sha256,
            permit.form_signature,
        )
        observed = (
            command.application_id,
            command.idempotency_key,
            command.release_sha256,
            command.resume_sha256,
            command.expected_form_signature,
        )
        if observed != expected:
            raise BrowserSafetyError(
                "SUBMISSION_COMMAND_DRIFT", "submission command differs from its frozen permit"
            )
        capabilities = command.capabilities
        if self._fake_submission:
            if capabilities.mode is not RuntimeMode.OFFLINE_FIXTURE:
                raise BrowserSafetyError(
                    "FAKE_GATEWAY_MODE_INVALID", "fake submission is limited to offline fixtures"
                )
        elif not capabilities.submission_allowed:
            raise BrowserSafetyError(
                "CAPABILITY_DENIED", "real submission requires explicit runtime capability"
            )


class FakeSubmissionGateway:
    """Fixture-only deterministic gateway with independent idempotency protection."""

    fixture_only = True

    def __init__(
        self,
        *,
        clock: Clock,
        outcome: SubmissionOutcome = SubmissionOutcome.CONFIRMED,
        diagnostic: str | None = None,
    ) -> None:
        self._clock = clock
        self._outcome = outcome
        self._diagnostic = diagnostic
        self._by_key: dict[str, SubmissionResult] = {}
        self._commands_by_key: dict[str, SubmissionCommand] = {}
        self._application_key: dict[str, str] = {}
        self.call_count = 0
        self.fake_side_effect_count = 0
        self.real_side_effect_count = 0

    async def submit(self, command: SubmissionCommand) -> SubmissionResult:
        self.call_count += 1
        if command.capabilities.mode is not RuntimeMode.OFFLINE_FIXTURE:
            raise BrowserSafetyError("FAKE_GATEWAY_MODE_INVALID", "fake gateway is fixture-only")
        existing = self._by_key.get(command.idempotency_key)
        if existing is not None:
            if self._commands_by_key[command.idempotency_key] != command:
                return SubmissionResult(
                    application_id=command.application_id,
                    attempt_id=command.attempt_id,
                    outcome=SubmissionOutcome.DENIED,
                    side_effect_may_have_occurred=False,
                    provider_submission_id=None,
                    response_fingerprint=None,
                    completed_at=self._clock.now(),
                    diagnostic="idempotency key was replayed with a different command",
                )
            return existing
        prior_key = self._application_key.get(command.application_id)
        if prior_key is not None and prior_key != command.idempotency_key:
            return SubmissionResult(
                application_id=command.application_id,
                attempt_id=command.attempt_id,
                outcome=SubmissionOutcome.DENIED,
                side_effect_may_have_occurred=False,
                provider_submission_id=None,
                response_fingerprint=None,
                completed_at=self._clock.now(),
                diagnostic="application already has a different submission idempotency key",
            )
        result = self._build_result(command)
        self._by_key[command.idempotency_key] = result
        self._commands_by_key[command.idempotency_key] = command
        self._application_key[command.application_id] = command.idempotency_key
        if self._outcome in {SubmissionOutcome.CONFIRMED, SubmissionOutcome.UNCERTAIN}:
            self.fake_side_effect_count += 1
        return result

    def _build_result(self, command: SubmissionCommand) -> SubmissionResult:
        fingerprint = sha256_contract(
            {
                "fixture": True,
                "application_id": command.application_id,
                "attempt_id": command.attempt_id,
                "idempotency_key": command.idempotency_key,
            }
        )
        if self._outcome is SubmissionOutcome.CONFIRMED:
            return SubmissionResult(
                application_id=command.application_id,
                attempt_id=command.attempt_id,
                outcome=self._outcome,
                side_effect_may_have_occurred=True,
                provider_submission_id=f"fixture-{command.attempt_id}",
                confirmation_evidence_ids=(fingerprint,),
                response_fingerprint=fingerprint,
                completed_at=self._clock.now(),
                diagnostic=self._diagnostic,
            )
        return SubmissionResult(
            application_id=command.application_id,
            attempt_id=command.attempt_id,
            outcome=self._outcome,
            side_effect_may_have_occurred=self._outcome is SubmissionOutcome.UNCERTAIN,
            provider_submission_id=None,
            response_fingerprint=fingerprint
            if self._outcome is SubmissionOutcome.UNCERTAIN
            else None,
            completed_at=self._clock.now(),
            diagnostic=self._diagnostic,
        )


class PlaywrightSubmissionGateway:
    """The only native-page click adapter; all other browser APIs stop before submit."""

    fixture_only = False

    def __init__(
        self,
        *,
        permit: FrozenSubmissionPermit,
        transport: SubmissionClickTransport,
        clock: Clock,
    ) -> None:
        if permit.ats_kind in {ATSKind.GENERIC, ATSKind.UNKNOWN}:
            raise BrowserSafetyError(
                "GENERIC_ATS_SUBMIT_FORBIDDEN", "cannot construct submit gateway for generic ATS"
            )
        self._permit = permit
        self._transport = transport
        self._clock = clock
        self._terminal: SubmissionResult | None = None
        self._terminal_command: SubmissionCommand | None = None

    async def submit(self, command: SubmissionCommand) -> SubmissionResult:
        self._validate_command(command)
        if self._terminal is not None:
            if command != self._terminal_command:
                raise BrowserSafetyError(
                    "DUPLICATE_RISK_DETECTED",
                    "terminal submission cannot be replayed with a different command",
                )
            return self._terminal
        try:
            observation = await self._transport.click_submit()
        except SubmissionTransportError as error:
            outcome = (
                SubmissionOutcome.UNCERTAIN
                if error.click_started
                else SubmissionOutcome.FAILED_BEFORE_SIDE_EFFECT
            )
            result = self._result(
                command,
                outcome=outcome,
                side_effect_may_have_occurred=error.click_started,
                diagnostic=str(error),
            )
        else:
            result = self._classify(command, observation)
        self._terminal = result
        self._terminal_command = command
        return result

    def _validate_command(self, command: SubmissionCommand) -> None:
        permit = self._permit
        if not command.capabilities.submission_allowed:
            raise BrowserSafetyError("CAPABILITY_DENIED", "real submit capability is absent")
        if command.capabilities.mode not in {RuntimeMode.PILOT, RuntimeMode.LIVE}:
            raise BrowserSafetyError("CAPABILITY_DENIED", "real submit requires pilot/live mode")
        if not permit.policy_validated or not permit.all_required_fields_valid:
            raise BrowserSafetyError("POLICY_NOT_VALIDATED", "final deterministic gates failed")
        if (
            command.application_id != permit.application_id
            or command.idempotency_key != permit.idempotency_key
            or command.release_sha256 != permit.release_sha256
            or command.resume_sha256 != permit.resume_sha256
            or command.expected_form_signature != permit.form_signature
        ):
            raise BrowserSafetyError(
                "SUBMISSION_COMMAND_DRIFT", "command differs from the validated frozen permit"
            )

    def _classify(
        self,
        command: SubmissionCommand,
        observation: object,
    ) -> SubmissionResult:
        from nope.ats.models import SubmissionClickObservation

        if not isinstance(observation, SubmissionClickObservation):
            raise TypeError("submission transport returned an invalid observation")
        if not observation.click_started:
            return self._result(
                command,
                outcome=SubmissionOutcome.FAILED_BEFORE_SIDE_EFFECT,
                side_effect_may_have_occurred=False,
                diagnostic=observation.diagnostic or "transport proved click did not start",
            )
        if observation.email_verification_required:
            return self._result(
                command,
                outcome=SubmissionOutcome.EMAIL_VERIFICATION_REQUIRED,
                side_effect_may_have_occurred=True,
                diagnostic=self._verification_diagnostic(observation),
            )
        response_success = observation.response_status is not None and (
            200 <= observation.response_status < 300
        )
        text = " ".join(
            value
            for value in (observation.confirmation_text, observation.response_body)
            if value is not None
        ).casefold()
        text_success = any(
            marker in text
            for marker in (
                "application submitted",
                "application received",
                "thanks for applying",
                "thank you for applying",
            )
        )
        explicit_failure = any(
            marker in text
            for marker in (
                "we couldn't submit your application",
                "we could not submit your application",
                "application submission was flagged as possible spam",
            )
        )
        if explicit_failure:
            return self._result(
                command,
                outcome=SubmissionOutcome.DENIED,
                side_effect_may_have_occurred=True,
                diagnostic="ATS explicitly rejected the submitted application",
            )
        if response_success and (text_success or observation.provider_submission_id is not None):
            fingerprint = sha256_contract(observation.model_dump(mode="json"))
            return SubmissionResult(
                application_id=command.application_id,
                attempt_id=command.attempt_id,
                outcome=SubmissionOutcome.CONFIRMED,
                side_effect_may_have_occurred=True,
                provider_submission_id=observation.provider_submission_id,
                confirmation_evidence_ids=(fingerprint,),
                response_fingerprint=fingerprint,
                completed_at=self._clock.now(),
                diagnostic=observation.diagnostic,
            )
        return self._result(
            command,
            outcome=SubmissionOutcome.UNCERTAIN,
            side_effect_may_have_occurred=True,
            diagnostic=observation.diagnostic
            or "click started but no tied confirmation evidence was captured",
        )

    @staticmethod
    def _verification_diagnostic(observation: object) -> str:
        from nope.ats.models import SubmissionClickObservation

        if not isinstance(observation, SubmissionClickObservation):
            raise TypeError("verification diagnostic requires a click observation")
        return json.dumps(
            {
                "kind": "greenhouse_email_verification_required",
                "final_url": observation.final_url,
                "response_url": observation.response_url,
                "response_status": observation.response_status,
                "response_body": observation.response_body,
                "verification_present_before_click": (
                    observation.verification_present_before_click
                ),
                "verification_present_after_click": (observation.email_verification_required),
                "verification_segment_count": observation.verification_segment_count,
                "verification_segments_populated": (observation.verification_segments_populated),
                "verification_submit_enabled": observation.verification_submit_enabled,
                "verification_error_text": observation.verification_error_text,
            },
            sort_keys=True,
        )[:24_000]

    def _result(
        self,
        command: SubmissionCommand,
        *,
        outcome: SubmissionOutcome,
        side_effect_may_have_occurred: bool,
        diagnostic: str,
    ) -> SubmissionResult:
        return SubmissionResult(
            application_id=command.application_id,
            attempt_id=command.attempt_id,
            outcome=outcome,
            side_effect_may_have_occurred=side_effect_may_have_occurred,
            provider_submission_id=None,
            response_fingerprint=None,
            completed_at=self._clock.now(),
            diagnostic=diagnostic,
        )
