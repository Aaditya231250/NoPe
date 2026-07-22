from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nope.contracts.base import Confidence, Score, Sha256
from nope.contracts.candidate import CandidateFact, VoiceProfile
from nope.contracts.enums import ClaimType
from nope.contracts.research import ResearchEvidence
from nope.contracts.runtime import RuntimeCapabilities


class WritingModel(BaseModel):
    """Strict immutable model for the writing package's internal typed boundary."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, validate_default=True)


class QuestionCategory(StrEnum):
    IMMUTABLE_PROFILE = "immutable_profile"
    AUTONOMY_POLICY = "autonomy_policy"
    REUSABLE_PROJECT = "reusable_project"
    REUSABLE_ROLE_FAMILY = "reusable_role_family"
    COMPANY_SPECIFIC = "company_specific"
    UNKNOWN_SENSITIVE = "unknown_sensitive"
    OPEN_ENDED = "open_ended"


class WritingQuestion(WritingModel):
    application_id: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    help_text: str | None = None
    required: bool
    minimum_characters: int = Field(default=1, ge=0, le=10_000)
    maximum_characters: int = Field(default=2_000, gt=0, le=10_000)
    role_family: str | None = None
    company_id: str | None = None
    company_name: str | None = None

    @model_validator(mode="after")
    def validate_bounds(self) -> WritingQuestion:
        if self.minimum_characters > self.maximum_characters:
            raise ValueError("minimum_characters cannot exceed maximum_characters")
        if self.required and self.maximum_characters < 1:
            raise ValueError("required questions must permit a non-empty answer")
        return self


class ClassifiedQuestion(WritingModel):
    category: QuestionCategory
    intent: str = Field(min_length=1)
    model_allowed: bool
    sensitive: bool
    rationale: str = Field(min_length=1)


class WritingPolicy(WritingModel):
    policy_sha256: Sha256
    evaluator_version: str = Field(default="writing-audits-v1", min_length=1)
    minimum_candidate_fact_confidence: Confidence = 0.90
    minimum_company_evidence_confidence: Confidence = 0.80
    minimum_voice_score: Score = 0.80
    minimum_relevance_score: Score = 0.70
    maximum_similarity: Score = 0.80
    maximum_candidate_facts: int = Field(default=8, gt=0, le=20)
    maximum_company_evidence: int = Field(default=6, gt=0, le=20)


class EvidenceBundle(WritingModel):
    candidate_facts: tuple[CandidateFact, ...] = ()
    company_evidence: tuple[ResearchEvidence, ...] = ()


class AnswerPlan(WritingModel):
    intent: str = Field(min_length=1)
    category: QuestionCategory
    candidate_release_id: str = Field(min_length=1)
    policy_sha256: Sha256
    candidate_facts: tuple[CandidateFact, ...]
    company_evidence: tuple[ResearchEvidence, ...]
    allowed_candidate_phrasings: tuple[str, ...]
    allowed_company_phrasings: tuple[str, ...]
    banned_phrases: tuple[str, ...]
    preferred_patterns: tuple[str, ...]
    minimum_characters: int
    maximum_characters: int
    required: bool
    evidence_sha256: Sha256


class DraftClaim(WritingModel):
    """Untrusted model claim metadata; specialist audits validate every field."""

    # JSON structured output necessarily represents tuples/enums as arrays/strings. Keep
    # the shape closed and constrained while allowing Pydantic's JSON-to-Python coercion.
    model_config = ConfigDict(extra="forbid", frozen=True, strict=False, validate_default=True)

    claim_id: str = Field(min_length=1)
    claim_text: str
    start_offset: int
    end_offset: int
    claim_type: ClaimType
    candidate_fact_ids: tuple[str, ...] = ()
    company_evidence_ids: tuple[str, ...] = ()
    confidence: Confidence


class StructuredDraft(WritingModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=False, validate_default=True)

    intent: str = Field(min_length=1)
    answer: str
    claims: tuple[DraftClaim, ...] = ()


class DraftArtifact(WritingModel):
    draft: StructuredDraft
    prompt_sha256: Sha256
    model_call_id: str | None
    from_writing_cache: bool


class WritingRequest(WritingModel):
    call_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    question: WritingQuestion
    candidate_facts: tuple[CandidateFact, ...]
    company_evidence: tuple[ResearchEvidence, ...] = ()
    voice_profile: VoiceProfile
    policy: WritingPolicy
    capabilities: RuntimeCapabilities
    previous_answers: tuple[str, ...] = ()
    reference_text: str | None = None

    @model_validator(mode="after")
    def validate_context(self) -> WritingRequest:
        if self.capabilities.run_id != self.run_id:
            raise ValueError("writing run_id must match the runtime capability token")
        return self
