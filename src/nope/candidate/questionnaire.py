from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from nope.candidate._hashing import sha256_bytes
from nope.contracts.base import Sha256
from nope.contracts.candidate import CalibrationInput
from nope.ports.clock import Clock


class QuestionnaireImportError(ValueError):
    """Raised when a questionnaire cannot be imported deterministically."""


class VerificationStatus(StrEnum):
    """Import status; none of these states means evidence-verified."""

    UNVERIFIED_INPUT = "unverified_input"
    UNRESOLVED = "unresolved"
    CONFIRM_REQUIRED = "confirm_required"
    CONFIRM_BEFORE_PILOT = "confirm_before_pilot"


class QuestionnaireAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    question_id: int = Field(gt=0)
    question: str = Field(min_length=1)
    answer: str
    status: VerificationStatus
    markers: tuple[str, ...] = ()
    verified: bool = False

    @model_validator(mode="after")
    def imported_answers_are_never_verified(self) -> Self:
        if self.verified:
            raise ValueError("questionnaire import cannot verify candidate facts")
        return self


class ImportedQuestionnaire(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    source_path: str
    source_sha256: Sha256
    imported_at: AwareDatetime
    answers: tuple[QuestionnaireAnswer, ...]

    @property
    def unresolved_question_ids(self) -> tuple[int, ...]:
        return tuple(
            answer.question_id
            for answer in self.answers
            if answer.status is not VerificationStatus.UNVERIFIED_INPUT
        )

    def calibration_input(self) -> CalibrationInput:
        return CalibrationInput(
            source_path=self.source_path,
            source_sha256=self.source_sha256,
            imported_at=self.imported_at,
            unresolved_question_ids=self.unresolved_question_ids,
            confirmed_for_pilot=False,
        )


class QuestionnaireCatalog(BaseModel):
    """Expected question text used to distinguish questions from numbered answer lists."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    questions: dict[int, str]

    @classmethod
    def from_markdown(cls, source: str | Path) -> QuestionnaireCatalog:
        path = Path(source).expanduser().resolve(strict=True)
        text = path.read_text(encoding="utf-8")
        questions: dict[int, str] = {}
        for line in text.splitlines():
            match = _QUESTION.match(line)
            if match is None:
                continue
            question_id = int(match.group("id"))
            question = _clean_question(match.group("question"))
            if question_id in questions:
                raise QuestionnaireImportError(f"duplicate catalog question ID: {question_id}")
            questions[question_id] = question
        if not questions:
            raise QuestionnaireImportError("questionnaire template has no numbered questions")
        return cls(questions=questions)

    def accepts(self, question_id: int, question: str) -> bool:
        expected = self.questions.get(question_id)
        return (
            expected is not None
            and _normalize_question(expected) == _normalize_question(question)
        )

_QUESTION = re.compile(
    r"^\s{0,3}(?:#{1,6}\s*)?(?:\*\*)?(?:Q(?:uestion)?\s*)?"
    r"(?P<id>\d{1,3})[.)]\s+(?P<question>.+?)(?:\*\*)?\s*$",
    re.IGNORECASE,
)
_ANSWER_PREFIX = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*)?Answer(?:\*\*)?\s*:\s?", re.I)
_CONFIRM_BEFORE_PILOT = re.compile(r"\bCONFIRM\s+BEFORE\s+PILOT\b")
_CONFIRM = re.compile(r"\bCONFIRM\b")
_UNKNOWN_EXACT = re.compile(
    r"^(?:unknown|unresolved|tbd|to be confirmed|not answered|n/?a)\.?$",
    re.IGNORECASE,
)
_UNKNOWN_MARKER = re.compile(r"\[(?:UNKNOWN|UNRESOLVED|TBD)\]")


class QuestionnaireImporter:
    """Import a numbered Markdown questionnaire without treating answers as verified facts."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def import_markdown(
        self,
        source: str | Path,
        *,
        catalog: QuestionnaireCatalog | None = None,
        expected_question_ids: frozenset[int] | None = None,
        forced_unresolved_question_ids: frozenset[int] = frozenset(),
    ) -> ImportedQuestionnaire:
        path = Path(source).expanduser().resolve(strict=True)
        if not path.is_file():
            raise QuestionnaireImportError(f"questionnaire is not a regular file: {path}")
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise QuestionnaireImportError("questionnaire must be UTF-8 Markdown") from error

        answers = _parse_answers(
            text,
            catalog=catalog,
            expected_question_ids=expected_question_ids,
        )
        if not answers:
            raise QuestionnaireImportError("questionnaire contains no numbered answers")
        present_ids = {answer.question_id for answer in answers}
        unknown_forced_ids = sorted(forced_unresolved_question_ids.difference(present_ids))
        if unknown_forced_ids:
            raise QuestionnaireImportError(
                f"forced unresolved IDs are not in the questionnaire: {unknown_forced_ids}"
            )
        answers = tuple(
            _force_unresolved(answer)
            if answer.question_id in forced_unresolved_question_ids
            else answer
            for answer in answers
        )
        imported_at = self._clock.now()
        _require_aware(imported_at)
        return ImportedQuestionnaire(
            source_path=str(path),
            source_sha256=sha256_bytes(raw),
            imported_at=imported_at,
            answers=answers,
        )


def _parse_answers(
    text: str,
    *,
    catalog: QuestionnaireCatalog | None,
    expected_question_ids: frozenset[int] | None,
) -> tuple[QuestionnaireAnswer, ...]:
    blocks: list[tuple[int, str, list[str]]] = []
    current: tuple[int, str, list[str]] | None = None
    seen: set[int] = set()

    for line in text.splitlines():
        match = _QUESTION.match(line)
        if match is not None:
            question_id = int(match.group("id"))
            raw_question = _clean_question(match.group("question"))
            is_expected = (
                catalog.accepts(question_id, raw_question)
                if catalog is not None
                else expected_question_ids is None or question_id in expected_question_ids
            )
            if is_expected:
                if question_id in seen:
                    raise QuestionnaireImportError(f"duplicate question ID: {question_id}")
                if current is not None:
                    blocks.append(current)
                question = (
                    catalog.questions[question_id]
                    if catalog is not None
                    else raw_question
                )
                if not question:
                    raise QuestionnaireImportError(f"question {question_id} has no text")
                current = (question_id, question, [])
                seen.add(question_id)
                continue
        if current is not None:
            current[2].append(line)

    if current is not None:
        blocks.append(current)

    answers = [_answer_from_block(*block) for block in blocks]
    present_ids = {answer.question_id for answer in answers}
    if catalog is not None:
        catalog_ids = frozenset(catalog.questions)
        if expected_question_ids is not None and not expected_question_ids.issubset(catalog_ids):
            unknown = sorted(expected_question_ids.difference(catalog_ids))
            raise QuestionnaireImportError(f"expected IDs are absent from catalog: {unknown}")
        required_ids = expected_question_ids or catalog_ids
        answers.extend(
            QuestionnaireAnswer(
                question_id=question_id,
                question=catalog.questions[question_id],
                answer="",
                status=VerificationStatus.UNRESOLVED,
                markers=("MISSING",),
                verified=False,
            )
            for question_id in sorted(required_ids.difference(present_ids))
        )
    elif expected_question_ids is not None:
        missing = sorted(expected_question_ids.difference(present_ids))
        if missing:
            raise QuestionnaireImportError(f"missing expected question IDs: {missing}")
    return tuple(sorted(answers, key=lambda answer: answer.question_id))


def _answer_from_block(question_id: int, question: str, lines: list[str]) -> QuestionnaireAnswer:
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines:
        lines[0] = _ANSWER_PREFIX.sub("", lines[0])
    answer = "\n".join(lines).strip()
    status, markers = _classify_status(answer)
    return QuestionnaireAnswer(
        question_id=question_id,
        question=question,
        answer=answer,
        status=status,
        markers=markers,
        verified=False,
    )


def _classify_status(answer: str) -> tuple[VerificationStatus, tuple[str, ...]]:
    if not answer or _UNKNOWN_EXACT.fullmatch(answer.strip()) or _UNKNOWN_MARKER.search(answer):
        return VerificationStatus.UNRESOLVED, ("UNRESOLVED",)
    if _CONFIRM_BEFORE_PILOT.search(answer):
        return VerificationStatus.CONFIRM_BEFORE_PILOT, ("CONFIRM BEFORE PILOT",)
    if _CONFIRM.search(answer):
        return VerificationStatus.CONFIRM_REQUIRED, ("CONFIRM",)
    return VerificationStatus.UNVERIFIED_INPUT, ()


def _force_unresolved(answer: QuestionnaireAnswer) -> QuestionnaireAnswer:
    return answer.model_copy(
        update={
            "status": VerificationStatus.UNRESOLVED,
            "markers": (*answer.markers, "OPERATOR_UNRESOLVED"),
            "verified": False,
        }
    )


def _clean_question(question: str) -> str:
    return question.strip("* ").strip()


def _normalize_question(question: str) -> str:
    return " ".join(question.casefold().split()).rstrip(":?")


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise QuestionnaireImportError("clock returned a timezone-naive timestamp")
