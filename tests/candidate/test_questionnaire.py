from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nope.candidate.questionnaire import (
    QuestionnaireCatalog,
    QuestionnaireImporter,
    QuestionnaireImportError,
    VerificationStatus,
)

pytestmark = pytest.mark.offline


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


def test_import_preserves_unresolved_and_confirm_markers_without_verifying(
    tmp_path: Path,
) -> None:
    template = tmp_path / "template.md"
    template.write_text(
        "# Calibration\n\n1. Legal name:\n2. Verified metric and evidence:\n"
        "3. Pilot-sensitive claim:\n4. Other authorization:\n",
        encoding="utf-8",
    )
    completed = tmp_path / "completed.md"
    completed_text = (
        "# Completed\n\n1. Legal name:\nAnswer: Synthetic Candidate\n\n"
        "2. Verified metric and evidence:\nAnswer: Reduced fixture latency. CONFIRM\n\n"
        "3. Pilot-sensitive claim:\n**Answer:** CONFIRM BEFORE PILOT: production scope\n\n"
        "4. Other authorization:\nAnswer: Unknown\n"
    )
    completed.write_text(completed_text, encoding="utf-8")
    instant = datetime(2026, 7, 22, 12, tzinfo=UTC)

    imported = QuestionnaireImporter(FixedClock(instant)).import_markdown(
        completed,
        catalog=QuestionnaireCatalog.from_markdown(template),
    )

    assert tuple(answer.status for answer in imported.answers) == (
        VerificationStatus.UNVERIFIED_INPUT,
        VerificationStatus.CONFIRM_REQUIRED,
        VerificationStatus.CONFIRM_BEFORE_PILOT,
        VerificationStatus.UNRESOLVED,
    )
    assert all(not answer.verified for answer in imported.answers)
    assert imported.source_sha256 == hashlib.sha256(completed_text.encode()).hexdigest()
    assert imported.imported_at == instant
    calibration = imported.calibration_input()
    assert calibration.unresolved_question_ids == (2, 3, 4)
    assert calibration.confirmed_for_pilot is False


def test_catalog_prevents_numbered_answer_items_from_becoming_questions(tmp_path: Path) -> None:
    template = tmp_path / "template.md"
    template.write_text("1. Describe ownership:\n2. Describe failure:\n", encoding="utf-8")
    completed = tmp_path / "completed.md"
    completed.write_text(
        "1. Describe ownership:\nAnswer:\n1. Built the fixture.\n2. Tested the fixture.\n\n"
        "2. Describe failure:\nAnswer: A synthetic race failed.\n",
        encoding="utf-8",
    )

    imported = QuestionnaireImporter(FixedClock(datetime.now(UTC))).import_markdown(
        completed,
        catalog=QuestionnaireCatalog.from_markdown(template),
    )

    assert len(imported.answers) == 2
    assert "1. Built the fixture." in imported.answers[0].answer
    assert "2. Tested the fixture." in imported.answers[0].answer


def test_import_records_missing_catalog_question_as_unresolved(tmp_path: Path) -> None:
    template = tmp_path / "template.md"
    template.write_text("1. First:\n2. Second:\n", encoding="utf-8")
    completed = tmp_path / "completed.md"
    completed.write_text("1. First:\nAnswer: done\n", encoding="utf-8")

    imported = QuestionnaireImporter(FixedClock(datetime.now(UTC))).import_markdown(
        completed,
        catalog=QuestionnaireCatalog.from_markdown(template),
    )

    assert imported.answers[1].question_id == 2
    assert imported.answers[1].answer == ""
    assert imported.answers[1].status is VerificationStatus.UNRESOLVED
    assert imported.answers[1].markers == ("MISSING",)


def test_operator_can_preserve_text_while_forcing_semantic_mismatch_unresolved(
    tmp_path: Path,
) -> None:
    completed = tmp_path / "completed.md"
    completed.write_text(
        "59. Small company conditions:\nAnswer: unrelated dates\n",
        encoding="utf-8",
    )

    imported = QuestionnaireImporter(FixedClock(datetime.now(UTC))).import_markdown(
        completed,
        forced_unresolved_question_ids=frozenset({59}),
    )

    assert imported.answers[0].answer == "unrelated dates"
    assert imported.answers[0].status is VerificationStatus.UNRESOLVED
    assert imported.answers[0].markers == ("OPERATOR_UNRESOLVED",)


def test_import_rejects_naive_clock(tmp_path: Path) -> None:
    completed = tmp_path / "completed.md"
    completed.write_text("1. First:\nAnswer: done\n", encoding="utf-8")

    with pytest.raises(QuestionnaireImportError, match="timezone-naive"):
        QuestionnaireImporter(FixedClock(datetime(2026, 7, 22))).import_markdown(completed)
