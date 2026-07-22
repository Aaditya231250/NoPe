from __future__ import annotations

from typing import Protocol

from nope.contracts.writing import GroundedAnswer, GuardrailEvaluation, ProposedResponse


class WritingAuditSink(Protocol):
    """Transactional persistence seam implemented by the composition/persistence layer."""

    async def record_proposed_response(self, response: ProposedResponse) -> None: ...

    async def record_answer_and_evaluations(
        self,
        answer: GroundedAnswer,
        evaluations: tuple[GuardrailEvaluation, ...],
    ) -> None: ...
