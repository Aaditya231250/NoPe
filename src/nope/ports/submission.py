from __future__ import annotations

from typing import Protocol

from nope.contracts.runtime import SubmissionCommand, SubmissionResult


class SubmissionGateway(Protocol):
    async def submit(self, command: SubmissionCommand) -> SubmissionResult: ...

