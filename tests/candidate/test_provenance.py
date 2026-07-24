from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest

from nope.candidate.provenance import (
    CandidateFactProposal,
    FactProposalError,
    propose_fact_from_questionnaire,
)
from nope.candidate.questionnaire import (
    ImportedQuestionnaire,
    QuestionnaireAnswer,
    VerificationStatus,
)

pytestmark = pytest.mark.offline


def _questionnaire(status: VerificationStatus) -> ImportedQuestionnaire:
    return ImportedQuestionnaire(
        source_path="/tmp/synthetic-questionnaire.md",
        source_sha256="a" * 64,
        imported_at=datetime(2026, 7, 22, tzinfo=UTC),
        answers=(
            QuestionnaireAnswer(
                question_id=7,
                question="What did you build?",
                answer="I built a deterministic fixture.",
                status=status,
                markers=(),
                verified=False,
            ),
        ),
    )


def _proposal() -> CandidateFactProposal:
    return CandidateFactProposal(
        fact_id="fact-fixture",
        question_id=7,
        category="project",
        claim="Built a deterministic fixture",
        allowed_uses=frozenset({"calibration"}),
        sensitivity="public_fixture",
    )


def test_fact_proposal_links_exact_answer_but_remains_unverified() -> None:
    evidence, fact = propose_fact_from_questionnaire(
        _questionnaire(VerificationStatus.UNVERIFIED_INPUT),
        _proposal(),
    )

    assert (
        evidence.content_sha256 == hashlib.sha256(b"I built a deterministic fixture.").hexdigest()
    )
    assert "truth remains unverified" in evidence.supports
    assert fact.source_refs == (evidence.evidence_id,)
    assert fact.verified is False
    assert fact.allowed_uses == frozenset({"calibration"})


def test_confirm_required_proposal_still_remains_unverified_and_tagged() -> None:
    _, fact = propose_fact_from_questionnaire(
        _questionnaire(VerificationStatus.CONFIRM_BEFORE_PILOT),
        _proposal(),
    )
    assert fact.verified is False
    assert "input_status:confirm_before_pilot" in fact.tags


def test_unresolved_answer_cannot_support_fact_proposal() -> None:
    with pytest.raises(FactProposalError, match="unresolved"):
        propose_fact_from_questionnaire(
            _questionnaire(VerificationStatus.UNRESOLVED),
            _proposal(),
        )
