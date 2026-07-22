from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from nope.candidate._hashing import canonical_sha256
from nope.contracts.base import Sha256
from nope.contracts.candidate import CalibrationInput, CandidateFact, VoiceProfile
from nope.ports.clock import Clock


class VoiceCalibrationError(ValueError):
    """Raised when explicit approval or voice-freeze requirements are not met."""


class CalibrationIntent(StrEnum):
    COMPANY = "company"
    ROLE = "role"
    HARDEST_PROBLEM = "hardest_problem"
    PROJECT = "project"
    OWNERSHIP = "ownership"
    DISTRIBUTED_SYSTEMS = "distributed_systems"
    LLM_SYSTEMS = "llm_systems"
    STARTUP_MOTIVATION = "startup_motivation"
    FAILURE_OR_DISAGREEMENT = "failure_or_disagreement"
    OPEN_ENDED = "open_ended"


REQUIRED_CALIBRATION_INTENTS = frozenset(CalibrationIntent)


DEFAULT_BANNED_PHRASES = (
    "I am particularly drawn to",
    "at the intersection of",
    "I am passionate about",
    "I thrive in fast-paced environments",
    "cutting-edge",
    "dynamic team",
    "innovative company",
    "strong problem-solving skills",
)

DEFAULT_PREFERRED_PATTERNS = (
    "I built",
    "The difficult part was",
    "I chose X because",
    "I tested this by",
    "That work taught me",
    "The part of this role that interests me is",
    "This is close to the kind of problem I worked on when",
)


class AnswerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    answer_id: str = Field(min_length=1)
    intent: CalibrationIntent
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    candidate_fact_ids: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    role_families: tuple[str, ...] = ()


class ApprovalAttestation(BaseModel):
    """An explicit operator event; code cannot silently infer candidate approval."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    approver_id: str = Field(min_length=1)
    candidate_confirmed_exact_text: Literal[True]
    approved_at: AwareDatetime


class ApprovedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    answer_id: str
    intent: CalibrationIntent
    question: str
    answer: str
    candidate_fact_ids: tuple[str, ...]
    tags: tuple[str, ...]
    role_families: tuple[str, ...]
    approver_id: str
    approved_at: AwareDatetime
    content_sha256: Sha256
    approved_by_candidate: Literal[True] = True

    @model_validator(mode="after")
    def content_hash_matches(self) -> ApprovedAnswer:
        expected = answer_content_sha256(
            answer_id=self.answer_id,
            intent=self.intent,
            question=self.question,
            answer=self.answer,
            candidate_fact_ids=self.candidate_fact_ids,
            tags=self.tags,
            role_families=self.role_families,
        )
        if self.content_sha256 != expected:
            raise ValueError("approved answer content hash does not match content")
        return self


def approve_answer(
    draft: AnswerDraft,
    *,
    attestation: ApprovalAttestation,
    candidate_facts: Mapping[str, CandidateFact],
) -> ApprovedAnswer:
    """Create an approved exemplar only after explicit candidate attestation."""

    _require_aware(attestation.approved_at)
    unknown = sorted(set(draft.candidate_fact_ids).difference(candidate_facts))
    if unknown:
        raise VoiceCalibrationError(f"approved answer references unknown facts: {unknown}")
    unverified = sorted(
        fact_id for fact_id in draft.candidate_fact_ids if not candidate_facts[fact_id].verified
    )
    if unverified:
        raise VoiceCalibrationError(f"approved answer references unverified facts: {unverified}")
    content_sha256 = answer_content_sha256(
        answer_id=draft.answer_id,
        intent=draft.intent,
        question=draft.question,
        answer=draft.answer,
        candidate_fact_ids=draft.candidate_fact_ids,
        tags=draft.tags,
        role_families=draft.role_families,
    )
    return ApprovedAnswer(
        **draft.model_dump(mode="python"),
        approver_id=attestation.approver_id,
        approved_at=attestation.approved_at,
        content_sha256=content_sha256,
        approved_by_candidate=True,
    )


def freeze_voice_profile(
    *,
    candidate_release_id: str,
    calibration: CalibrationInput,
    approved_answers: tuple[ApprovedAnswer, ...],
    clock: Clock,
    banned_phrases: tuple[str, ...] = DEFAULT_BANNED_PHRASES,
    preferred_patterns: tuple[str, ...] = DEFAULT_PREFERRED_PATTERNS,
) -> VoiceProfile:
    """Freeze a style profile only after all ten representative intents are approved."""

    if not candidate_release_id.strip():
        raise VoiceCalibrationError("candidate_release_id must not be empty")
    duplicates = sorted(
        answer_id
        for answer_id, count in Counter(answer.answer_id for answer in approved_answers).items()
        if count > 1
    )
    if duplicates:
        raise VoiceCalibrationError(f"duplicate approved answer IDs: {duplicates}")
    covered = {answer.intent for answer in approved_answers}
    missing = sorted(intent.value for intent in REQUIRED_CALIBRATION_INTENTS.difference(covered))
    if missing:
        raise VoiceCalibrationError(f"missing approved calibration intents: {missing}")
    if len(approved_answers) < 10:
        raise VoiceCalibrationError("at least ten candidate-approved answers are required")
    if not banned_phrases:
        raise VoiceCalibrationError("voice profile requires at least one banned phrase")
    if not preferred_patterns:
        raise VoiceCalibrationError("voice profile requires at least one preferred pattern")

    frozen_at = clock.now()
    _require_aware(frozen_at)
    profile_hash = canonical_sha256(
        {
            "candidate_release_id": candidate_release_id,
            "questionnaire_sha256": calibration.source_sha256,
            "approved_answer_hashes": tuple(
                sorted(answer.content_sha256 for answer in approved_answers)
            ),
            "banned_phrases": banned_phrases,
            "preferred_patterns": preferred_patterns,
        }
    )
    return VoiceProfile(
        profile_id=f"voice-{profile_hash[:20]}",
        candidate_release_id=candidate_release_id,
        questionnaire_sha256=calibration.source_sha256,
        approved_answer_ids=tuple(sorted(answer.answer_id for answer in approved_answers)),
        banned_phrases=banned_phrases,
        preferred_patterns=preferred_patterns,
        frozen_at=frozen_at,
    )


def answer_content_sha256(
    *,
    answer_id: str,
    intent: CalibrationIntent,
    question: str,
    answer: str,
    candidate_fact_ids: tuple[str, ...],
    tags: tuple[str, ...],
    role_families: tuple[str, ...],
) -> Sha256:
    return canonical_sha256(
        {
            "answer_id": answer_id,
            "intent": intent,
            "question": question,
            "answer": answer,
            "candidate_fact_ids": candidate_fact_ids,
            "tags": tags,
            "role_families": role_families,
        }
    )


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise VoiceCalibrationError("approval/freeze timestamps must be timezone-aware")
