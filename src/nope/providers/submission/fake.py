from __future__ import annotations

from collections.abc import Mapping
from threading import Lock

from nope.contracts.enums import RuntimeMode
from nope.contracts.runtime import SubmissionCommand, SubmissionResult
from nope.providers.counters import GatewayCounters
from nope.providers.errors import (
    FixtureNotFoundError,
    GatewayCapabilityError,
    GatewayRequestError,
)


class FakeSubmissionGateway:
    """Deterministic offline submission simulator.

    The fake never owns a browser or external transport. A fixture result is keyed by
    attempt ID, and repeated identical commands return the same result from the local
    cache. Conflicting reuse of an attempt ID fails closed.
    """

    def __init__(
        self,
        results: Mapping[str, SubmissionResult],
        *,
        counters: GatewayCounters | None = None,
    ) -> None:
        self._results = dict(results)
        self._commands: dict[str, SubmissionCommand] = {}
        self._lock = Lock()
        self.counters = counters or GatewayCounters()

    async def submit(self, command: SubmissionCommand) -> SubmissionResult:
        self.counters.increment("requests")
        try:
            self._assert_offline(command)
            with self._lock:
                previous = self._commands.get(command.attempt_id)
                if previous is not None:
                    if previous != command:
                        raise GatewayRequestError(
                            "submission attempt ID was reused with a different command"
                        )
                    self.counters.increment("cache_hits")
                    return self._results[command.attempt_id]

                result = self._results.get(command.attempt_id)
                if result is None:
                    raise FixtureNotFoundError(
                        f"no submission fixture for attempt {command.attempt_id!r}"
                    )
                if (
                    result.attempt_id != command.attempt_id
                    or result.application_id != command.application_id
                ):
                    raise GatewayRequestError(
                        "submission fixture does not match the command identity"
                    )
                self._commands[command.attempt_id] = command
                self.counters.increment("fixture_calls")
                return result
        except (FixtureNotFoundError, GatewayCapabilityError, GatewayRequestError):
            self.counters.increment("failures")
            raise

    @staticmethod
    def _assert_offline(command: SubmissionCommand) -> None:
        capabilities = command.capabilities
        if capabilities.mode is not RuntimeMode.OFFLINE_FIXTURE:
            raise GatewayCapabilityError(
                "fake submission gateway is restricted to offline fixture mode"
            )
        if any(
            (
                capabilities.external_network_allowed,
                capabilities.paid_ai_allowed,
                capabilities.submission_allowed,
            )
        ):
            raise GatewayCapabilityError(
                "offline fake submission requires zero-side-effect capabilities"
            )
