from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa

from nope.persistence.engine import create_sqlite_engine
from nope.persistence.schema_v1 import (
    application_responses,
    guardrail_evaluations,
    metadata,
    submission_attempts,
)
from nope.runtime.vertical_slice import run_offline_vertical_slice

pytestmark = pytest.mark.offline


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 7, 22, 12, tzinfo=UTC)


@pytest.mark.asyncio
async def test_rejected_exact_artifacts_and_uncertain_attempt_survive_full_pipeline(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(f"sqlite:///{tmp_path / 'adversarial.db'}")
    metadata.create_all(engine)

    result = await run_offline_vertical_slice(engine, tmp_path / "proof", FixedClock())

    with engine.connect() as connection:
        response_rows = connection.execute(
            sa.select(
                application_responses.c.response_id,
                application_responses.c.value,
            )
        ).all()
        rejected_response = next(
            response for response in response_rows if response.value == "I led a global launch."
        )
        evaluations = connection.execute(
            sa.select(
                guardrail_evaluations.c.subject_id,
                guardrail_evaluations.c.passed,
                guardrail_evaluations.c.reason_code,
                guardrail_evaluations.c.observed_value,
            ).where(guardrail_evaluations.c.subject_id == rejected_response.response_id)
        ).all()
        uncertain = connection.execute(
            sa.select(
                submission_attempts.c.outcome,
                submission_attempts.c.side_effect_may_have_occurred,
            ).where(submission_attempts.c.attempt_id == "attempt-uncertain-crash")
        ).one()

    assert len(evaluations) == 7
    assert any(evaluation.passed is False for evaluation in evaluations)
    assert all(evaluation.subject_id == rejected_response.response_id for evaluation in evaluations)
    assert any(
        evaluation.observed_value
        and "I led a global launch." in str(evaluation.observed_value)
        for evaluation in evaluations
    )
    assert uncertain.outcome == "uncertain"
    assert uncertain.side_effect_may_have_occurred is True
    assert result.real_submission_side_effects == 0

    exported = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (*result.report_paths.values(), result.proof_path)
    )
    assert "I led a global launch." not in exported
