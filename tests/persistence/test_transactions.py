from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
import sqlalchemy as sa
from sqlalchemy import Engine

from nope.contracts.enums import ApplicationState, SubmissionOutcome
from nope.contracts.runtime import StateTransition, SubmissionResult
from nope.persistence.models import (
    ApplicationRecord,
    SubmissionIntent,
    SubmissionReceiptRecord,
)
from nope.persistence.repositories import ConcurrencyConflictError, LedgerIntegrityError
from nope.persistence.schema_v1 import (
    applications,
    audit_events,
    submission_attempts,
    submission_receipts,
)
from nope.persistence.uow import UnitOfWork
from nope.runtime.engine import RuntimeStateEngine
from nope.runtime.package_freezer import freeze_application_package

pytestmark = pytest.mark.offline

NOW = datetime(2026, 7, 22, 9, 30, tzinfo=UTC)
SHA_A = "a" * 64
SHA_B = "b" * 64


def test_unit_of_work_rolls_back_every_write(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    with pytest.raises(RuntimeError, match="abort"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.create_application(application_factory())
            raise RuntimeError("abort")

    with seeded_ledger_engine.connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(applications)) == 0


def test_transition_is_atomic_versioned_and_audited(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.create_application(application_factory())

    transition = StateTransition(
        application_id="application-1",
        from_state=ApplicationState.DISCOVERED,
        to_state=ApplicationState.PARSED,
        reason_code="JOB_PARSED",
        evidence_ids=("snapshot-1",),
        occurred_at=NOW + timedelta(seconds=1),
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.transition_application(transition, expected_version=0, run_id="run-1") == 1

    with UnitOfWork(seeded_ledger_engine) as ledger:
        application = ledger.get_application("application-1")
        assert application.current_state is ApplicationState.PARSED
        assert application.version == 1
        with pytest.raises(ConcurrencyConflictError, match="stale"):
            ledger.transition_application(transition, expected_version=0, run_id="run-1")

    with seeded_ledger_engine.connect() as connection:
        event = connection.execute(sa.select(audit_events)).mappings().one()
        assert event["prior_state"] == "discovered"
        assert event["new_state"] == "parsed"
        assert event["evidence_ids"] == ["snapshot-1"]


def test_concurrent_compare_and_transition_allows_exactly_one_winner(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.create_application(application_factory())

    barrier = Barrier(2)

    def contend(reason: str) -> str:
        transition = StateTransition(
            application_id="application-1",
            from_state=ApplicationState.DISCOVERED,
            to_state=ApplicationState.PARSED,
            reason_code=reason,
            occurred_at=NOW + timedelta(seconds=1),
        )
        barrier.wait()
        try:
            with UnitOfWork(seeded_ledger_engine) as ledger:
                ledger.transition_application(
                    transition,
                    expected_version=0,
                    run_id="run-1",
                )
        except ConcurrencyConflictError:
            return "conflict"
        return "won"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(contend, ("PARSE_A", "PARSE_B")))

    assert sorted(outcomes) == ["conflict", "won"]


def _submission_result(
    *,
    application_id: str,
    attempt_id: str,
    outcome: SubmissionOutcome,
    side_effect: bool,
) -> SubmissionResult:
    return SubmissionResult(
        application_id=application_id,
        attempt_id=attempt_id,
        outcome=outcome,
        side_effect_may_have_occurred=side_effect,
        provider_submission_id="provider-1" if outcome is SubmissionOutcome.CONFIRMED else None,
        confirmation_evidence_ids=("confirmation-1",)
        if outcome is SubmissionOutcome.CONFIRMED
        else (),
        response_fingerprint=SHA_A if outcome is SubmissionOutcome.CONFIRMED else None,
        completed_at=NOW + timedelta(seconds=4),
        diagnostic=None,
    )


def test_submission_intent_side_effect_and_receipt_are_transactional_and_idempotent(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    record = application_factory(state=ApplicationState.POLICY_VALIDATED)
    intent = SubmissionIntent(
        attempt_id="attempt-1",
        application_id=record.application_id,
        idempotency_key=SHA_A,
        release_sha256=SHA_B,
        resume_sha256=SHA_A,
        form_signature=SHA_B,
        started_at=NOW + timedelta(seconds=1),
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.create_application(record)
        assert ledger.record_submission_intent(intent, expected_version=0, run_id="run-1")

    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.current_state(record.application_id) is ApplicationState.SUBMITTING
        assert ledger.record_submission_intent(intent, expected_version=0, run_id="run-1") is False
        assert ledger.mark_submission_side_effect_started(intent.attempt_id)

    receipt = SubmissionReceiptRecord(
        receipt_id="receipt-1",
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        confirmation_kind="fixture_confirmation",
        provider_submission_id="provider-1",
        response_fingerprint=SHA_A,
        evidence_ids=("confirmation-1",),
        confirmed_at=NOW + timedelta(seconds=4),
    )
    result = _submission_result(
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        outcome=SubmissionOutcome.CONFIRMED,
        side_effect=True,
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.record_submission_result(result, run_id="run-1", receipt=receipt)

    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.current_state(record.application_id) is ApplicationState.CONFIRMATION_CAPTURED
        assert ledger.has_submission_receipt(record.application_id)
        assert ledger.record_submission_result(result, run_id="run-1", receipt=receipt) is False
    with seeded_ledger_engine.connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(submission_receipts)) == 1


def test_email_verification_checkpoint_is_durable_without_completing_attempt(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    record = application_factory(state=ApplicationState.POLICY_VALIDATED)
    intent = SubmissionIntent(
        attempt_id="attempt-verification",
        application_id=record.application_id,
        idempotency_key=SHA_A,
        release_sha256=SHA_B,
        resume_sha256=SHA_A,
        form_signature=SHA_B,
        started_at=NOW + timedelta(seconds=1),
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.create_application(record)
        ledger.record_submission_intent(intent, expected_version=0, run_id="run-1")
        ledger.mark_submission_side_effect_started(intent.attempt_id)

    checkpoint = SubmissionResult(
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        outcome=SubmissionOutcome.EMAIL_VERIFICATION_REQUIRED,
        side_effect_may_have_occurred=True,
        provider_submission_id=None,
        response_fingerprint=None,
        completed_at=NOW + timedelta(seconds=2),
        diagnostic='{"response_status": 422, "verification_segments_populated": 8}',
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.record_submission_checkpoint(checkpoint, run_id="run-1")
        assert ledger.record_submission_checkpoint(checkpoint, run_id="run-1") is False

    with seeded_ledger_engine.connect() as connection:
        attempt = (
            connection.execute(
                sa.select(submission_attempts).where(
                    submission_attempts.c.attempt_id == intent.attempt_id
                )
            )
            .mappings()
            .one()
        )
        assert attempt["completed_at"] is None
        assert attempt["outcome"] == "email_verification_required"
        assert attempt["diagnostic"] == checkpoint.diagnostic

    receipt = SubmissionReceiptRecord(
        receipt_id="receipt-verification",
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        confirmation_kind="fixture_confirmation",
        provider_submission_id="provider-1",
        response_fingerprint=SHA_A,
        evidence_ids=("confirmation-1",),
        confirmed_at=NOW + timedelta(seconds=4),
    )
    confirmed = _submission_result(
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        outcome=SubmissionOutcome.CONFIRMED,
        side_effect=True,
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.record_submission_result(confirmed, run_id="run-1", receipt=receipt)


def test_result_failure_rolls_back_attempt_and_state_together(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    record = application_factory(state=ApplicationState.POLICY_VALIDATED)
    intent = SubmissionIntent(
        attempt_id="attempt-rollback",
        application_id=record.application_id,
        idempotency_key=SHA_A,
        release_sha256=SHA_B,
        resume_sha256=SHA_A,
        form_signature=SHA_B,
        started_at=NOW,
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.create_application(record)
        ledger.record_submission_intent(intent, expected_version=0, run_id="run-1")

    confirmed = _submission_result(
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        outcome=SubmissionOutcome.CONFIRMED,
        side_effect=True,
    )
    receipt = SubmissionReceiptRecord(
        receipt_id="receipt-rollback",
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        confirmation_kind="fixture_confirmation",
        evidence_ids=("confirmation-1",),
        confirmed_at=NOW + timedelta(seconds=4),
    )
    with pytest.raises(LedgerIntegrityError, match="side-effect boundary"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.record_submission_result(confirmed, run_id="run-1", receipt=receipt)

    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.current_state(record.application_id) is ApplicationState.SUBMITTING
        pending = ledger.pending_submission_recovery()
        assert len(pending) == 1
        assert pending[0].classification == "safe_before_side_effect"


def test_committed_side_effect_boundary_cannot_be_downgraded(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    record = application_factory(state=ApplicationState.POLICY_VALIDATED)
    intent = SubmissionIntent(
        attempt_id="attempt-monotonic",
        application_id=record.application_id,
        idempotency_key=SHA_A,
        release_sha256=SHA_B,
        resume_sha256=SHA_A,
        form_signature=SHA_B,
        started_at=NOW,
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.create_application(record)
        ledger.record_submission_intent(intent, expected_version=0, run_id="run-1")
    with UnitOfWork(seeded_ledger_engine) as ledger:
        assert ledger.mark_submission_side_effect_started(intent.attempt_id)

    contradicted = _submission_result(
        application_id=record.application_id,
        attempt_id=intent.attempt_id,
        outcome=SubmissionOutcome.FAILED_BEFORE_SIDE_EFFECT,
        side_effect=False,
    )
    with pytest.raises(LedgerIntegrityError, match="cannot downgrade"):
        with UnitOfWork(seeded_ledger_engine) as ledger:
            ledger.record_submission_result(contradicted, run_id="run-1")

    with UnitOfWork(seeded_ledger_engine) as ledger:
        pending = ledger.pending_submission_recovery()
        assert len(pending) == 1
        assert pending[0].classification == "uncertain_side_effect"


def test_package_attach_and_state_edge_commit_atomically(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    record = application_factory(state=ApplicationState.ANSWERS_PREPARED)
    package = freeze_application_package(
        package_id="package-1",
        application_id=record.application_id,
        job_id=record.job_id,
        release_sha256=SHA_B,
        resume_sha256=record.resume_sha256,
        policy_sha256=record.policy_sha256,
        evidence_bundle_sha256=SHA_A,
        inspected_form_signature=SHA_B,
        question_ids=("question-1",),
        selected_answer_ids=("answer-1",),
        prepared_at=NOW + timedelta(seconds=1),
        expires_at=NOW + timedelta(hours=1),
    )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.create_application(record)

    with UnitOfWork(seeded_ledger_engine, run_id="run-1") as ledger:
        assert (
            ledger.record_prepared_package(
                package,
                artifact_path="artifacts/package-1.json",
                expected_version=0,
                run_id="run-1",
            )
            == 1
        )
        RuntimeStateEngine(ledger).transition(
            application_id=record.application_id,
            to_state=ApplicationState.PACKAGE_FROZEN,
            reason_code="PACKAGE_FROZEN",
            occurred_at=NOW + timedelta(seconds=2),
        )

    with UnitOfWork(seeded_ledger_engine) as ledger:
        stored = ledger.get_application(record.application_id)
        assert stored.current_state is ApplicationState.PACKAGE_FROZEN
        assert stored.package_sha256 == package.package_sha256
        assert stored.form_signature == package.inspected_form_signature
        assert stored.package_artifact_path == "artifacts/package-1.json"
        assert stored.version == 2


def test_crash_recovery_classifies_pre_click_and_ambiguous_attempts(
    seeded_ledger_engine: Engine,
    application_factory: Callable[..., ApplicationRecord],
) -> None:
    with UnitOfWork(seeded_ledger_engine) as ledger:
        for number in (1, 2):
            record = application_factory(number, state=ApplicationState.POLICY_VALIDATED)
            ledger.create_application(record)
            ledger.record_submission_intent(
                SubmissionIntent(
                    attempt_id=f"attempt-{number}",
                    application_id=record.application_id,
                    idempotency_key=f"{number + 500:064x}",
                    release_sha256=SHA_B,
                    resume_sha256=SHA_A,
                    form_signature=SHA_B,
                    started_at=NOW + timedelta(seconds=number),
                ),
                expected_version=0,
                run_id="run-1",
            )
    with UnitOfWork(seeded_ledger_engine) as ledger:
        ledger.mark_submission_side_effect_started("attempt-2")

    with UnitOfWork(seeded_ledger_engine) as ledger:
        recovery = ledger.pending_submission_recovery()

    assert [attempt.classification for attempt in recovery] == [
        "safe_before_side_effect",
        "uncertain_side_effect",
    ]
