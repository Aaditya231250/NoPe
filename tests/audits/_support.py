from __future__ import annotations

from datetime import UTC, datetime

from nope.contracts.candidate import CandidateFact, VoiceProfile
from nope.contracts.research import ResearchEvidence
from nope.writing import AnswerPlan, QuestionCategory, WritingPolicy, WritingQuestion

NOW = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)


def writing_policy() -> WritingPolicy:
    return WritingPolicy(policy_sha256="a" * 64)


def writing_question(**updates: object) -> WritingQuestion:
    question = WritingQuestion(
        application_id="application-1",
        question_id="question-1",
        label="Why Acme for this backend role?",
        required=True,
        minimum_characters=20,
        maximum_characters=300,
        role_family="backend",
        company_id="company-acme",
        company_name="Acme",
    )
    return question.model_copy(update=updates)


def answer_plan() -> AnswerPlan:
    fact = CandidateFact(
        fact_id="fact-queue",
        category="distributed_systems",
        claim="I built a deterministic queue processor.",
        source_refs=("candidate-evidence-1",),
        verified=True,
        confidence=0.95,
        allowed_uses=frozenset({"application_answer"}),
        prohibited_phrasings=("I led a global launch",),
        tags=("backend",),
        sensitivity="public",
    )
    evidence = ResearchEvidence(
        evidence_id="company-evidence-1",
        company_id="company-acme",
        job_id="job-1",
        topic="product",
        claim="Acme builds reliable storage systems.",
        source_url="https://example.test/acme",
        source_sha256="b" * 64,
        retrieved_at=NOW,
        support_text="Acme builds reliable storage systems.",
        confidence=0.90,
    )
    return AnswerPlan(
        intent="company_role_motivation",
        category=QuestionCategory.COMPANY_SPECIFIC,
        candidate_release_id="candidate-release-1",
        policy_sha256="a" * 64,
        candidate_facts=(fact,),
        company_evidence=(evidence,),
        allowed_candidate_phrasings=(fact.claim,),
        allowed_company_phrasings=(evidence.claim,),
        banned_phrases=("I am passionate about",),
        preferred_patterns=("I built",),
        minimum_characters=20,
        maximum_characters=300,
        required=True,
        evidence_sha256="c" * 64,
    )


def voice_profile() -> VoiceProfile:
    return VoiceProfile(
        profile_id="voice-1",
        candidate_release_id="candidate-release-1",
        questionnaire_sha256="d" * 64,
        approved_answer_ids=tuple(f"approved-{index}" for index in range(10)),
        banned_phrases=("I am passionate about",),
        preferred_patterns=("I built",),
        frozen_at=NOW,
    )


def accepted_answer() -> str:
    return (
        "Acme builds reliable storage systems. I want to work on reliable storage. "
        "I built a deterministic queue processor."
    )
