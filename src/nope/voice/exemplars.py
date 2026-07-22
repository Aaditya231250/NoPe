from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from nope.contracts.base import Sha256
from nope.voice.profile import ApprovedAnswer, CalibrationIntent


class ExemplarLoadError(ValueError):
    """Raised when an approved-answer corpus is malformed or ambiguous."""


class VoiceExemplar(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    answer_id: str
    intent: CalibrationIntent
    answer: str
    candidate_fact_ids: tuple[str, ...]
    tags: tuple[str, ...]
    role_families: tuple[str, ...]
    content_sha256: Sha256


class ExemplarQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    intent: CalibrationIntent | None = None
    tags: frozenset[str] = frozenset()
    role_family: str | None = None
    maximum_results: int = Field(default=3, gt=0, le=10)


class ExemplarMatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    exemplar: VoiceExemplar
    score: int = Field(ge=0)
    reasons: tuple[str, ...]


class ExemplarStore:
    """Deterministic in-memory retrieval over candidate-approved answers only."""

    def __init__(self, approved_answers: tuple[ApprovedAnswer, ...]) -> None:
        ids = [answer.answer_id for answer in approved_answers]
        if len(ids) != len(set(ids)):
            raise ExemplarLoadError("approved-answer corpus contains duplicate IDs")
        self._exemplars = tuple(
            VoiceExemplar(
                answer_id=answer.answer_id,
                intent=answer.intent,
                answer=answer.answer,
                candidate_fact_ids=answer.candidate_fact_ids,
                tags=answer.tags,
                role_families=answer.role_families,
                content_sha256=answer.content_sha256,
            )
            for answer in approved_answers
        )

    @classmethod
    def from_json_directory(cls, directory: str | Path) -> ExemplarStore:
        try:
            root = Path(directory).expanduser().resolve(strict=True)
        except OSError as error:
            raise ExemplarLoadError(f"approved-answer path is unavailable: {directory}") from error
        if not root.is_dir():
            raise ExemplarLoadError(f"approved-answer path is not a directory: {root}")
        answers: list[ApprovedAnswer] = []
        for path in sorted(root.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                answers.append(ApprovedAnswer.model_validate(payload, strict=True))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
                raise ExemplarLoadError(f"invalid approved-answer file: {path.name}") from error
        if not answers:
            raise ExemplarLoadError("approved-answer directory contains no JSON exemplars")
        return cls(tuple(answers))

    def retrieve(self, query: ExemplarQuery) -> tuple[ExemplarMatch, ...]:
        matches = [self._score(exemplar, query) for exemplar in self._exemplars]
        relevant = [match for match in matches if match.score > 0]
        relevant.sort(key=lambda match: (-match.score, match.exemplar.answer_id))
        return tuple(relevant[: query.maximum_results])

    def _score(self, exemplar: VoiceExemplar, query: ExemplarQuery) -> ExemplarMatch:
        score = 0
        reasons: list[str] = []
        if query.intent is not None and exemplar.intent is query.intent:
            score += 8
            reasons.append("intent")
        if query.role_family is not None:
            normalized_role = query.role_family.casefold()
            if any(role.casefold() == normalized_role for role in exemplar.role_families):
                score += 4
                reasons.append("role_family")
        exemplar_tags = {tag.casefold() for tag in exemplar.tags}
        overlapping_tags = sorted(tag for tag in query.tags if tag.casefold() in exemplar_tags)
        if overlapping_tags:
            score += len(overlapping_tags) * 2
            reasons.extend(f"tag:{tag}" for tag in overlapping_tags)
        return ExemplarMatch(exemplar=exemplar, score=score, reasons=tuple(reasons))
