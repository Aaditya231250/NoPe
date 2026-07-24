from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from sqlalchemy import Engine

from nope.contracts.enums import (
    ApplicationState,
    ATSKind,
    GuardrailClass,
    GuardrailReasonCode,
    RuntimeMode,
)
from nope.contracts.forms import ApplicationQuestion, FormFillAttempt
from nope.contracts.writing import GuardrailEvaluation, ProposedResponse
from nope.persistence.browser_sink import SqliteBrowserFailureSink
from nope.persistence.models import ApplicationRecord, BrowserRunRecord
from nope.persistence.repositories import ConcurrencyConflictError, LedgerIntegrityError
from nope.persistence.schema_v1 import (
    application_responses,
    browser_runs,
    guardrail_evaluations,
)
from nope.persistence.uow import UnitOfWork

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 12, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64


def _question(number: int = 1) -> ApplicationQuestion:
    return ApplicationQuestion(
        question_id=f"browser-question-{number}",
        application_id="application-1",
        stable_key=f"unknown_required_{number}",
        label=f"Exact required question {number}",
        help_text=None,
        kind="textarea",
        required=True,
        semantic_key=None,
        sensitive=True,
        form_signature=SHA_A,
    )


def _response(number: int = 1) -> ProposedResponse:
    return ProposedResponse(
        response_id=f"browser-response-{number}",
        application_id="application-1",
        question_id=f"browser-question-{number}",
        value={"status": "not_prepared", "exact_answer": f"candidate value {number}"},
        source="deterministic",
        sensitive=True,
        created_at=NOW,
    )


def _evaluation(
    number: int = 1,
    *,
    evaluation_id: str = "browser-evaluation-1",
) -> GuardrailEvaluation:
    return GuardrailEvaluation(
        evaluation_id=evaluation_id,
        application_id="application-1",
        stage="form_revalidation",
        guardrail_id="quality.mapping_threshold",
        guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
        subject_kind="response",
        subject_id=f"browser-response-{number}",
        passed=False,
        observed_value={"exact_answer": f"candidate value {number}"},
        required_value={"frozen_response_present": True},
        reason_code=GuardrailReasonCode.REQUIRED_FIELD_UNKNOWN,
        detail="required question was not safely answered",
        policy_sha256=SHA_B,
        evaluator_version="browser-ats-v1.1",
        evaluated_at=NOW,
    )


def _fill_attempt() -> FormFillAttempt:
    return FormFillAttempt(
        fill_attempt_id="fill-attempt-1",
        application_id="application-1",
        question_id="browser-question-1",
        mapping_id="mapping-1",
        response_id="browser-response-1",
        browser_run_id="browser-run-1",
        result="validation_rejected",
        validation_message="exact provider validation reason",
        locator_signature=SHA_A,
        form_signature_before=SHA_A,
        form_signature_after=SHA_A,
        attempted_at=NOW,
    )


def _seed_browser_run(
    engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    with UnitOfWork(engine) as ledger:
        ledger.create_application(
            application_factory(state=ApplicationState.SUBMISSION_FORM_OPENED)
        )
        ledger.record_browser_run(
            BrowserRunRecord(
                browser_run_id="browser-run-1",
                application_id="application-1",
                mode=RuntimeMode.OFFLINE_FIXTURE,
                ats_kind=ATSKind.ASHBY,
                start_state=ApplicationState.SUBMISSION_FORM_OPENED,
                started_at=NOW,
            )
        )


@pytest.mark.asyncio
async def test_sink_commits_exact_browser_failure_in_loss_proof_order(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_browser_run(seeded_ledger_engine, application_factory)
    sink = SqliteBrowserFailureSink(seeded_ledger_engine)

    await sink.record_question_response_then_evaluation(_question(), _response(), _evaluation())
    await sink.record_fill_attempt(_fill_attempt())
    await sink.record_fill_attempt(_fill_attempt())

    with seeded_ledger_engine.connect() as connection:
        stored_response = (
            connection.execute(
                sa.select(application_responses).where(
                    application_responses.c.response_id == "browser-response-1"
                )
            )
            .mappings()
            .one()
        )
        stored_evaluation = connection.execute(sa.select(guardrail_evaluations)).mappings().one()
        stored_run = connection.execute(sa.select(browser_runs)).mappings().one()

    assert stored_response["value"] == {
        "status": "not_prepared",
        "exact_answer": "candidate value 1",
    }
    assert stored_response["redaction_class"] == "sensitive"
    assert stored_evaluation["observed_value"] == {"exact_answer": "candidate value 1"}
    assert stored_run["field_attempts"] == [_fill_attempt().model_dump(mode="json")]


@pytest.mark.asyncio
async def test_evaluation_collision_cannot_erase_newly_committed_response(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_browser_run(seeded_ledger_engine, application_factory)
    sink = SqliteBrowserFailureSink(seeded_ledger_engine)
    await sink.record_question_response_then_evaluation(_question(), _response(), _evaluation())

    with pytest.raises(LedgerIntegrityError, match="evaluation ID collision"):
        await sink.record_question_response_then_evaluation(
            _question(2),
            _response(2),
            _evaluation(2, evaluation_id="browser-evaluation-1"),
        )

    with seeded_ledger_engine.connect() as connection:
        assert (
            connection.scalar(
                sa.select(sa.func.count())
                .select_from(application_responses)
                .where(application_responses.c.response_id == "browser-response-2")
            )
            == 1
        )
        assert connection.scalar(sa.select(sa.func.count()).select_from(guardrail_evaluations)) == 1


@pytest.mark.asyncio
async def test_fill_attempt_collision_is_rejected_without_overwrite(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_browser_run(seeded_ledger_engine, application_factory)
    sink = SqliteBrowserFailureSink(seeded_ledger_engine)
    original = _fill_attempt()
    await sink.record_fill_attempt(original)

    with pytest.raises(LedgerIntegrityError, match="fill attempt ID collision"):
        await sink.record_fill_attempt(
            original.model_copy(update={"validation_message": "different reason"})
        )

    with seeded_ledger_engine.connect() as connection:
        stored = connection.scalar(sa.select(browser_runs.c.field_attempts))
    assert stored == [original.model_dump(mode="json")]


def test_browser_run_finishes_once_with_terminal_diagnostics(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    _seed_browser_run(seeded_ledger_engine, application_factory)
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.finish_browser_run(
            "browser-run-1",
            end_state=ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
            form_signature=SHA_A,
            ended_at=NOW,
            result="blocked",
            error_code="REQUIRED_FIELD_UNKNOWN",
            error_detail="exact deterministic fixture reason",
        )
    with pytest.raises(ConcurrencyConflictError, match="already finished"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.finish_browser_run(
                "browser-run-1",
                end_state=ApplicationState.SKIPPED_UNKNOWN_REQUIRED_FIELD,
                form_signature=SHA_A,
                ended_at=NOW,
                result="blocked",
            )
