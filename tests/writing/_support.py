from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from nope.contracts.candidate import CandidateFact, VoiceProfile
from nope.contracts.enums import RuntimeMode
from nope.contracts.research import ResearchEvidence
from nope.contracts.runtime import RuntimeCapabilities
from nope.contracts.writing import GroundedAnswer, GuardrailEvaluation, ProposedResponse
from nope.writing import (
    AnswerPlan,
    QuestionClassifier,
    StructuredDraft,
    WritingPolicy,
    WritingQuestion,
    WritingRequest,
)
from nope.writing.planner import AnswerPlanner
from nope.writing.retrieval import EvidenceRetriever

SHA = "a" * 64
NOW = datetime(2026, 7, 22, 12, 0, tzinfo=UTC)


class FixedClock:
    def now(self) -> datetime:
        return NOW


class RecordingSink:
    def __init__(self, *, fail_response: bool = False, fail_audit: bool = False) -> None:
        self.events: list[str] = []
        self.responses: list[ProposedResponse] = []
        self.answers: list[GroundedAnswer] = []
        self.evaluations: list[GuardrailEvaluation] = []
        self._fail_response = fail_response
        self._fail_audit = fail_audit

    async def record_proposed_response(self, response: ProposedResponse) -> None:
        self.events.append("response")
        if self._fail_response:
            raise RuntimeError("response persistence failed")
        self.responses.append(response)

    async def record_answer_and_evaluations(
        self,
        answer: GroundedAnswer,
        evaluations: tuple[GuardrailEvaluation, ...],
    ) -> None:
        self.events.append("audit")
        if self._fail_audit:
            raise RuntimeError("audit persistence failed")
        if not self.responses:
            raise AssertionError("audit persisted before its exact proposed response")
        self.answers.append(answer)
        self.evaluations.extend(evaluations)


def capabilities() -> RuntimeCapabilities:
    return RuntimeCapabilities(
        run_id="run-writing",
        mode=RuntimeMode.OFFLINE_FIXTURE,
        release_id=None,
        external_network_allowed=False,
        paid_ai_allowed=False,
        submission_allowed=False,
        attended=False,
    )


def verified_fact() -> CandidateFact:
    return CandidateFact(
        fact_id="fact-queue",
        category="distributed_systems",
        claim="I built a deterministic queue processor.",
        source_refs=("candidate-evidence-1",),
        verified=True,
        confidence=0.95,
        allowed_uses=frozenset({"application_answer"}),
        approved_phrasings=(),
        prohibited_phrasings=("I led a global launch",),
        tags=("backend", "queue"),
        sensitivity="public",
    )


def unverified_fact() -> CandidateFact:
    return verified_fact().model_copy(
        update={
            "fact_id": "fact-unverified",
            "claim": "I served millions of users.",
            "verified": False,
            "confidence": 0.5,
        }
    )


def company_evidence() -> ResearchEvidence:
    return ResearchEvidence(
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


def voice_profile() -> VoiceProfile:
    return VoiceProfile(
        profile_id="voice-1",
        candidate_release_id="candidate-release-1",
        questionnaire_sha256="c" * 64,
        approved_answer_ids=tuple(f"approved-{index}" for index in range(10)),
        banned_phrases=("I am passionate about", "I am particularly drawn to"),
        preferred_patterns=("I built", "The difficult part was"),
        frozen_at=NOW,
    )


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


def writing_policy(**updates: object) -> WritingPolicy:
    policy = WritingPolicy(policy_sha256=SHA)
    return policy.model_copy(update=updates)


def writing_request(**updates: object) -> WritingRequest:
    request = WritingRequest(
        call_id="call-writing-1",
        run_id="run-writing",
        question=writing_question(),
        candidate_facts=(verified_fact(), unverified_fact()),
        company_evidence=(company_evidence(),),
        voice_profile=voice_profile(),
        policy=writing_policy(),
        capabilities=capabilities(),
    )
    return request.model_copy(update=updates)


def accepted_draft() -> StructuredDraft:
    path = Path(__file__).with_name("goldens") / "accepted_draft.json"
    return StructuredDraft.model_validate(json.loads(path.read_text(encoding="utf-8")))


def answer_plan(request: WritingRequest | None = None) -> AnswerPlan:
    active = request or writing_request()
    classification = QuestionClassifier().classify(active.question)
    evidence = EvidenceRetriever().retrieve(
        question=active.question,
        classification=classification,
        candidate_facts=active.candidate_facts,
        company_evidence=active.company_evidence,
        policy=active.policy,
    )
    return AnswerPlanner().plan(
        question=active.question,
        classification=classification,
        evidence=evidence,
        voice_profile=active.voice_profile,
        policy=active.policy,
    )
