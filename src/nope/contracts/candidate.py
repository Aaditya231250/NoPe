from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, Field

from nope.contracts.base import Confidence, ContractModel, PositiveInt, Sha256


class ResumeArtifact(ContractModel):
    absolute_path: str
    sha256: Sha256
    mime_type: Literal["application/pdf"] = "application/pdf"
    size_bytes: PositiveInt
    release_id: str


class CandidateFact(ContractModel):
    fact_id: str
    category: str
    claim: str
    source_refs: tuple[str, ...]
    verified: bool
    confidence: Confidence
    allowed_uses: frozenset[str]
    approved_phrasings: tuple[str, ...] = ()
    prohibited_phrasings: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    sensitivity: str


class ProjectCard(ContractModel):
    project_id: str
    name: str
    one_line_summary: str
    problem: str
    motivation: str
    architecture: tuple[str, ...]
    technologies: tuple[str, ...]
    individual_contribution: tuple[str, ...]
    hard_decisions: tuple[str, ...]
    tradeoffs: tuple[str, ...]
    failures_and_debugging: tuple[str, ...]
    evaluation_method: tuple[str, ...]
    verified_metrics: tuple[str, ...]
    lessons: tuple[str, ...]
    role_relevance_tags: tuple[str, ...]
    source_refs: tuple[str, ...]


class CalibrationInput(ContractModel):
    source_path: str
    source_sha256: Sha256
    imported_at: AwareDatetime
    unresolved_question_ids: tuple[int, ...] = ()
    confirmed_for_pilot: bool = False


class VoiceProfile(ContractModel):
    profile_id: str
    candidate_release_id: str
    questionnaire_sha256: Sha256
    approved_answer_ids: tuple[str, ...] = Field(min_length=10)
    banned_phrases: tuple[str, ...]
    preferred_patterns: tuple[str, ...]
    frozen_at: AwareDatetime
