from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa

from nope.persistence.engine import create_sqlite_engine
from nope.persistence.schema_v1 import (
    application_responses,
    guardrail_evaluations,
    metadata,
    runs,
    submission_attempts,
)
from nope.runtime.vertical_slice import run_offline_vertical_slice

pytestmark = pytest.mark.offline


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 7, 22, 12, tzinfo=UTC)


@pytest.mark.asyncio
async def test_offline_vertical_slice_proves_success_and_fail_closed_paths(
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(f"sqlite:///{tmp_path / 'vertical-slice.db'}")
    metadata.create_all(engine)

    result = await run_offline_vertical_slice(engine, tmp_path / "proof", FixedClock())

    assert result.state_counts == {
        "confirmation_captured": 1,
        "rejected_hard": 1,
        "skipped_answer_guardrail": 1,
        "skipped_unknown_required_field": 1,
        "submission_uncertain": 1,
    }
    assert result.receipt_count == 1
    assert result.model_requests == 2
    assert result.web_requests == 1
    assert result.browser_sessions == 3
    assert result.real_submission_side_effects == 0
    assert result.proof_path.is_file()
    assert all(path.is_file() for path in result.report_paths.values())

    proof = json.loads(result.proof_path.read_text(encoding="utf-8"))
    counters = proof["counters"]
    assert counters["model_external_calls"] == 0
    assert counters["model_paid_calls"] == 0
    assert counters["web_external_calls"] == 0
    assert counters["browser_external_calls"] == 0
    assert counters["real_submission_side_effects"] == 0
    assert counters["writing_rewrite_or_retry_calls"] == 0
    assert counters["uncertain_recovery_gateway_calls"] == 0
    assert counters["fake_submission_calls"] == 1

    with engine.connect() as connection:
        response_rows = connection.execute(
            sa.select(
                application_responses.c.response_id,
                application_responses.c.value,
            )
        ).all()
        responses = {row.response_id: row.value for row in response_rows}
        rejected_response_id = next(
            response_id
            for response_id, value in responses.items()
            if value == "I led a global launch."
        )
        assert any(
            isinstance(value, dict)
            and value.get("status") == "not_prepared"
            and value.get("stable_key") == "clearance_details"
            for value in responses.values()
        )

        rejected_evaluations = connection.execute(
            sa.select(
                guardrail_evaluations.c.passed,
                guardrail_evaluations.c.subject_id,
                guardrail_evaluations.c.reason_code,
                guardrail_evaluations.c.observed_value,
            ).where(guardrail_evaluations.c.subject_id == rejected_response_id)
        ).all()
        assert len(rejected_evaluations) == 7
        assert any(row.passed is False for row in rejected_evaluations)
        assert all(row.subject_id == rejected_response_id for row in rejected_evaluations)

        uncertain_attempt = connection.execute(
            sa.select(
                submission_attempts.c.outcome,
                submission_attempts.c.side_effect_may_have_occurred,
            ).where(submission_attempts.c.attempt_id == "attempt-uncertain-crash")
        ).one()
        assert uncertain_attempt.outcome == "uncertain"
        assert uncertain_attempt.side_effect_may_have_occurred is True

        stored_counters = connection.scalar(
            sa.select(runs.c.counters).where(runs.c.run_id == "run-offline-vertical-slice")
        )
        assert stored_counters == counters

    exported = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (*result.report_paths.values(), result.proof_path)
    )
    assert "NoPe campaign report" in exported
    assert "I led a global launch." not in exported
    assert "Describe active security clearance" not in exported
    assert "candidate@example.test" not in exported
    assert "[REDACTED:" in exported
