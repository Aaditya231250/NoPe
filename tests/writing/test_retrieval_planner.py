from __future__ import annotations

import pytest

from nope.writing.classifier import QuestionClassifier
from nope.writing.planner import AnswerPlanner
from nope.writing.retrieval import EvidenceRetriever

from ._support import (
    company_evidence,
    unverified_fact,
    verified_fact,
    voice_profile,
    writing_policy,
    writing_question,
)

pytestmark = pytest.mark.offline


def test_retrieval_excludes_unverified_low_confidence_and_disallowed_facts() -> None:
    question = writing_question()
    classification = QuestionClassifier().classify(question)
    low_confidence = verified_fact().model_copy(
        update={"fact_id": "fact-low", "confidence": 0.89}
    )
    disallowed = verified_fact().model_copy(
        update={"fact_id": "fact-calibration", "allowed_uses": frozenset({"calibration"})}
    )

    bundle = EvidenceRetriever().retrieve(
        question=question,
        classification=classification,
        candidate_facts=(unverified_fact(), low_confidence, disallowed, verified_fact()),
        company_evidence=(company_evidence(),),
        policy=writing_policy(),
    )

    assert tuple(fact.fact_id for fact in bundle.candidate_facts) == ("fact-queue",)
    assert tuple(item.evidence_id for item in bundle.company_evidence) == (
        "company-evidence-1",
    )


def test_retrieval_never_places_sensitive_policy_facts_in_a_prose_prompt() -> None:
    question = writing_question()
    classification = QuestionClassifier().classify(question)
    sensitive = verified_fact().model_copy(
        update={
            "fact_id": "fact-authorization",
            "claim": "I am authorized to work in India.",
            "tags": ("backend",),
            "sensitivity": "work_authorization_legal",
        }
    )

    bundle = EvidenceRetriever().retrieve(
        question=question,
        classification=classification,
        candidate_facts=(sensitive, verified_fact()),
        company_evidence=(company_evidence(),),
        policy=writing_policy(),
    )

    assert tuple(fact.fact_id for fact in bundle.candidate_facts) == ("fact-queue",)


def test_planner_is_deterministic_and_exposes_only_exact_allowed_phrasings() -> None:
    question = writing_question()
    classification = QuestionClassifier().classify(question)
    bundle = EvidenceRetriever().retrieve(
        question=question,
        classification=classification,
        candidate_facts=(verified_fact(),),
        company_evidence=(company_evidence(),),
        policy=writing_policy(),
    )
    planner = AnswerPlanner()

    first = planner.plan(
        question=question,
        classification=classification,
        evidence=bundle,
        voice_profile=voice_profile(),
        policy=writing_policy(),
    )
    second = planner.plan(
        question=question,
        classification=classification,
        evidence=bundle,
        voice_profile=voice_profile(),
        policy=writing_policy(),
    )

    assert first == second
    assert first.allowed_candidate_phrasings == (
        "I built a deterministic queue processor.",
    )
    assert first.allowed_company_phrasings == (
        "Acme builds reliable storage systems.",
    )
    assert len(first.evidence_sha256) == 64
