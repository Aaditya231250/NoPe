from __future__ import annotations

from datetime import datetime
from typing import Protocol

from pydantic import AwareDatetime

from nope.contracts.base import ContractModel


class VerificationMailRequest(ContractModel):
    application_id: str
    requested_at: AwareDatetime
    timeout_seconds: int
    poll_interval_seconds: int


class VerificationCode:
    """Ephemeral verification secret; deliberately not serializable or loggable."""

    __slots__ = ("_code", "message_id", "received_at")

    def __init__(self, *, code: str, message_id: str, received_at: datetime) -> None:
        self._code = code
        self.message_id = message_id
        self.received_at = received_at

    def reveal_once(self) -> str:
        code = self._code
        self._code = ""
        return code

    def __repr__(self) -> str:
        return "VerificationCode(code='[REDACTED]')"


class MailGateway(Protocol):
    async def wait_for_greenhouse_code(
        self, request: VerificationMailRequest
    ) -> VerificationCode | None: ...
