from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from nope.contracts.candidate import CalibrationInput, CandidateFact
from nope.voice.profile import (
    AnswerDraft,
    ApprovalAttestation,
    ApprovedAnswer,
    CalibrationIntent,
    VoiceCalibrationError,
    approve_answer,
    freeze_voice_profile,
)

pytestmark = pytest.mark.offline

SHA = "a" * 64
INSTANT = datetime(2026, 7, 22, 12, tzinfo=UTC)


class FixedClock:
    def now(self) -> datetime:
        return INSTANT


def _fact(*, verified: bool = True) -> CandidateFact:
    return CandidateFact(
        fact_id="fact-fixture",
        category="project",
        claim="Built a deterministic fixture",
        source_refs=("evidence-fixture",),
        verified=verified,
        confidence=1.0,
        allowed_uses=frozenset({"application"}),
        approved_phrasings=(),
        tags=("backend",),
        sensitivity="public_fixture",
    )


def _attestation() -> ApprovalAttestation:
    return ApprovalAttestation(
        approver_id="synthetic-candidate",
        candidate_confirmed_exact_text=True,
        approved_at=INSTANT,
    )


def _approved_answers() -> tuple[ApprovedAnswer, ...]:
    fact = _fact()
    return tuple(
        approve_answer(
            AnswerDraft(
                answer_id=f"answer-{intent.value}",
                intent=intent,
                question=f"Synthetic question for {intent.value}?",
                answer=f"I built a deterministic fixture for {intent.value} testing.",
                candidate_fact_ids=(fact.fact_id,),
                tags=("backend", intent.value),
                role_families=("infrastructure",),
            ),
            attestation=_attestation(),
            candidate_facts={fact.fact_id: fact},
        )
        for intent in CalibrationIntent
    )


def _calibration() -> CalibrationInput:
    return CalibrationInput(
        source_path="/tmp/synthetic-questionnaire.md",
        source_sha256=SHA,
        imported_at=INSTANT,
        unresolved_question_ids=(59,),
        confirmed_for_pilot=False,
    )


def test_approval_requires_all_referenced_facts_to_be_verified() -> None:
    draft = AnswerDraft(
        answer_id="answer-project",
        intent=CalibrationIntent.PROJECT,
        question="What did you build?",
        answer="I built a deterministic fixture.",
        candidate_fact_ids=("fact-fixture",),
    )

    with pytest.raises(VoiceCalibrationError, match="unverified"):
        approve_answer(
            draft,
            attestation=_attestation(),
            candidate_facts={"fact-fixture": _fact(verified=False)},
        )


def test_approval_rejects_unknown_fact_id() -> None:
    draft = AnswerDraft(
        answer_id="answer-project",
        intent=CalibrationIntent.PROJECT,
        question="What did you build?",
        answer="I built a deterministic fixture.",
        candidate_fact_ids=("missing",),
    )
    with pytest.raises(VoiceCalibrationError, match="unknown"):
        approve_answer(draft, attestation=_attestation(), candidate_facts={})


def test_approved_answer_detects_content_hash_tampering() -> None:
    approved = _approved_answers()[0]
    payload = approved.model_dump(mode="python")
    payload["answer"] = "Tampered text"

    with pytest.raises(ValidationError, match="content hash"):
        ApprovedAnswer(**payload)


def test_voice_freeze_requires_all_ten_representative_intents() -> None:
    answers = _approved_answers()
    with pytest.raises(VoiceCalibrationError, match="missing approved calibration intents"):
        freeze_voice_profile(
            candidate_release_id="candidate-v1",
            calibration=_calibration(),
            approved_answers=answers[:-1],
            clock=FixedClock(),
        )


def test_voice_profile_freeze_is_deterministic_and_keeps_questionnaire_hash() -> None:
    answers = _approved_answers()

    first = freeze_voice_profile(
        candidate_release_id="candidate-v1",
        calibration=_calibration(),
        approved_answers=answers,
        clock=FixedClock(),
    )
    second = freeze_voice_profile(
        candidate_release_id="candidate-v1",
        calibration=_calibration(),
        approved_answers=tuple(reversed(answers)),
        clock=FixedClock(),
    )

    assert first.profile_id == second.profile_id
    assert first.questionnaire_sha256 == SHA
    assert first.approved_answer_ids == tuple(sorted(answer.answer_id for answer in answers))
    assert len(first.approved_answer_ids) == 10
