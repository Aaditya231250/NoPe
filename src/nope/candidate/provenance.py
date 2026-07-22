from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from nope.candidate._hashing import sha256_bytes
from nope.candidate.questionnaire import ImportedQuestionnaire, VerificationStatus
from nope.contracts.candidate import CandidateFact
from nope.contracts.evidence import SourceEvidence


class FactProposalError(ValueError):
    """Raised when an operator-authored proposal has no usable source answer."""


class CandidateFactProposal(BaseModel):
    """Operator-authored interpretation of an answer; never evidence verification."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    fact_id: str = Field(min_length=1)
    question_id: int = Field(gt=0)
    category: str = Field(min_length=1)
    claim: str = Field(min_length=1)
    allowed_uses: frozenset[str] = frozenset({"calibration"})
    approved_phrasings: tuple[str, ...] = ()
    prohibited_phrasings: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    sensitivity: str = Field(min_length=1)


def propose_fact_from_questionnaire(
    questionnaire: ImportedQuestionnaire,
    proposal: CandidateFactProposal,
) -> tuple[SourceEvidence, CandidateFact]:
    """Link an explicit claim proposal to exact input while keeping it unverified."""

    answers = tuple(
        answer
        for answer in questionnaire.answers
        if answer.question_id == proposal.question_id
    )
    if len(answers) != 1:
        raise FactProposalError(
            f"questionnaire does not contain exactly one answer for question {proposal.question_id}"
        )
    answer = answers[0]
    if not answer.answer.strip() or answer.status is VerificationStatus.UNRESOLVED:
        raise FactProposalError(
            f"question {proposal.question_id} is unresolved and cannot support a fact proposal"
        )
    evidence_id = (
        f"questionnaire:{questionnaire.source_sha256[:12]}:q{proposal.question_id}"
    )
    evidence = SourceEvidence(
        evidence_id=evidence_id,
        source_kind="candidate_questionnaire_input",
        source_locator=f"{questionnaire.source_path}#question-{proposal.question_id}",
        retrieved_at=questionnaire.imported_at,
        content_sha256=sha256_bytes(answer.answer.encode("utf-8")),
        supports=(
            f"candidate supplied source text for {proposal.fact_id}; "
            "factual truth remains unverified"
        ),
        confidence=1.0,
    )
    fact = CandidateFact(
        fact_id=proposal.fact_id,
        category=proposal.category,
        claim=proposal.claim,
        source_refs=(evidence_id,),
        verified=False,
        confidence=0.5,
        allowed_uses=proposal.allowed_uses,
        approved_phrasings=proposal.approved_phrasings,
        prohibited_phrasings=proposal.prohibited_phrasings,
        tags=(*proposal.tags, f"input_status:{answer.status.value}"),
        sensitivity=proposal.sensitivity,
    )
    return evidence, fact
