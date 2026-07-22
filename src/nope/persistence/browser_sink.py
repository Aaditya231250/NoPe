from __future__ import annotations

from sqlalchemy import Engine

from nope.contracts.forms import ApplicationQuestion, FormFillAttempt
from nope.contracts.writing import GuardrailEvaluation, ProposedResponse
from nope.persistence.repositories import LedgerIntegrityError
from nope.persistence.uow import UnitOfWork


class SqliteBrowserFailureSink:
    """Loss-proof adapter for exact browser/fill failure telemetry."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    async def record_response(self, response: ProposedResponse) -> None:
        with UnitOfWork(self._engine) as ledger:
            ledger.ensure_proposed_response(
                response,
                redaction_class="sensitive" if response.sensitive else "public",
            )

    async def record_question_response_then_evaluation(
        self,
        question: ApplicationQuestion,
        response: ProposedResponse,
        evaluation: GuardrailEvaluation,
    ) -> None:
        if response.question_id != question.question_id:
            raise LedgerIntegrityError(
                "browser failure response must reference the observed question"
            )
        if (
            evaluation.subject_kind != "response"
            or evaluation.subject_id != response.response_id
            or evaluation.application_id != response.application_id
        ):
            raise LedgerIntegrityError(
                "browser failure evaluation must reference the exact response"
            )

        # Commit the exact question and response first. If the subsequent immutable
        # evaluation transaction fails, the failed response remains recoverable.
        with UnitOfWork(self._engine) as ledger:
            ledger.ensure_question(question)
            ledger.ensure_proposed_response(
                response,
                redaction_class="sensitive" if response.sensitive else "public",
            )
        with UnitOfWork(self._engine) as ledger:
            ledger.ensure_guardrail_evaluation(evaluation)

    async def record_evaluation(self, evaluation: GuardrailEvaluation) -> None:
        with UnitOfWork(self._engine) as ledger:
            ledger.ensure_guardrail_evaluation(evaluation)

    async def record_fill_attempt(self, attempt: FormFillAttempt) -> None:
        with UnitOfWork(self._engine) as ledger:
            ledger.append_browser_fill_attempt(attempt)
