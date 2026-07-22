from __future__ import annotations

from sqlalchemy import Engine

from nope.contracts.writing import GroundedAnswer, GuardrailEvaluation, ProposedResponse
from nope.persistence.repositories import LedgerIntegrityError
from nope.persistence.uow import UnitOfWork


class SqliteWritingAuditSink:
    """Short-transaction adapter for the writing pipeline's async sink protocol."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    async def record_proposed_response(self, response: ProposedResponse) -> None:
        # Deliberately commit this exact value before deterministic critics run.
        with UnitOfWork(self._engine) as ledger:
            ledger.record_proposed_response(
                response,
                redaction_class="sensitive" if response.sensitive else "public",
            )

    async def record_answer_and_evaluations(
        self,
        answer: GroundedAnswer,
        evaluations: tuple[GuardrailEvaluation, ...],
    ) -> None:
        if not evaluations:
            raise LedgerIntegrityError("a grounded answer requires guardrail evaluations")
        application_ids = {evaluation.application_id for evaluation in evaluations}
        evaluator_versions = {evaluation.evaluator_version for evaluation in evaluations}
        if len(application_ids) != 1 or len(evaluator_versions) != 1:
            raise LedgerIntegrityError(
                "answer evaluations must share one application and evaluator version"
            )
        if any(
            evaluation.subject_kind != "response"
            or evaluation.subject_id != answer.response_id
            for evaluation in evaluations
        ):
            raise LedgerIntegrityError(
                "writing evaluations must reference the grounded answer response"
            )

        application_id = next(iter(application_ids))
        evaluator_version = next(iter(evaluator_versions))
        created_at = max(evaluation.evaluated_at for evaluation in evaluations)
        # Answer plus the complete evaluation set are all-or-nothing. The response
        # remains durable if this later transaction fails.
        with UnitOfWork(self._engine) as ledger:
            ledger.record_grounded_answer(
                answer,
                application_id=application_id,
                evaluator_version=evaluator_version,
                created_at=created_at,
            )
            for evaluation in evaluations:
                ledger.record_guardrail_evaluation(evaluation)
