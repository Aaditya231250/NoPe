from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from nope.audits import AuditCoordinator
from nope.contracts.writing import GroundedAnswer, GuardrailEvaluation, ProposedResponse
from nope.ports.clock import Clock
from nope.writing._hashing import canonical_sha256
from nope.writing.classifier import QuestionClassifier
from nope.writing.models import WritingRequest
from nope.writing.persistence import WritingAuditSink
from nope.writing.planner import AnswerPlanner
from nope.writing.retrieval import EvidenceRetriever
from nope.writing.writer import ApplicationWriter


class ProseGenerationDeniedError(ValueError):
    """Raised when a question must be answered by policy/profile services, not a model."""


class WritingOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    response: ProposedResponse
    answer: GroundedAnswer
    evaluations: tuple[GuardrailEvaluation, ...]
    model_calls: int
    from_writing_cache: bool


class WritingPipeline:
    """Single-pass proposal -> durable response -> audit -> durable decision pipeline."""

    def __init__(
        self,
        *,
        writer: ApplicationWriter,
        sink: WritingAuditSink,
        clock: Clock,
        classifier: QuestionClassifier | None = None,
        retriever: EvidenceRetriever | None = None,
        planner: AnswerPlanner | None = None,
        audits: AuditCoordinator | None = None,
    ) -> None:
        self._writer = writer
        self._sink = sink
        self._clock = clock
        self._classifier = classifier or QuestionClassifier()
        self._retriever = retriever or EvidenceRetriever()
        self._planner = planner or AnswerPlanner()
        self._audits = audits or AuditCoordinator()

    async def prepare(self, request: WritingRequest) -> WritingOutcome:
        classification = self._classifier.classify(request.question)
        if not classification.model_allowed:
            raise ProseGenerationDeniedError(classification.rationale)
        evidence = self._retriever.retrieve(
            question=request.question,
            classification=classification,
            candidate_facts=request.candidate_facts,
            company_evidence=request.company_evidence,
            policy=request.policy,
        )
        plan = self._planner.plan(
            question=request.question,
            classification=classification,
            evidence=evidence,
            voice_profile=request.voice_profile,
            policy=request.policy,
        )
        artifact = await self._writer.draft(
            call_id=request.call_id,
            run_id=request.run_id,
            question=request.question,
            plan=plan,
            capabilities=request.capabilities,
        )
        claimed_fact_ids = tuple(
            dict.fromkeys(
                fact_id for claim in artifact.draft.claims for fact_id in claim.candidate_fact_ids
            )
        )
        claimed_company_ids = tuple(
            dict.fromkeys(
                evidence_id
                for claim in artifact.draft.claims
                for evidence_id in claim.company_evidence_ids
            )
        )
        planned_facts = {fact.fact_id: fact for fact in plan.candidate_facts}
        candidate_source_ids = tuple(
            dict.fromkeys(
                source
                for fact_id in claimed_fact_ids
                if fact_id in planned_facts
                for source in planned_facts[fact_id].source_refs
            )
        )
        response_digest = canonical_sha256(
            {
                "application_id": request.question.application_id,
                "question_id": request.question.question_id,
                "answer": artifact.draft.answer,
                "prompt_sha256": artifact.prompt_sha256,
            }
        )
        response_id = f"response-{response_digest[:24]}"
        response = ProposedResponse(
            response_id=response_id,
            application_id=request.question.application_id,
            question_id=request.question.question_id,
            value=artifact.draft.answer,
            source="model",
            sensitive=False,
            candidate_fact_ids=claimed_fact_ids,
            evidence_ids=tuple(dict.fromkeys((*candidate_source_ids, *claimed_company_ids))),
            prompt_sha256=artifact.prompt_sha256,
            model_call_id=artifact.model_call_id,
            created_at=self._clock.now(),
        )

        # This await is the safety boundary: evaluation may not start until the exact
        # proposed value has been made durable by the injected repository implementation.
        await self._sink.record_proposed_response(response)
        answer, evaluations = self._audits.audit(
            request=request,
            plan=plan,
            response=response,
            draft=artifact.draft,
            evaluated_at=self._clock.now(),
        )
        await self._sink.record_answer_and_evaluations(answer, evaluations)
        return WritingOutcome(
            response=response,
            answer=answer,
            evaluations=evaluations,
            model_calls=0 if artifact.from_writing_cache else 1,
            from_writing_cache=artifact.from_writing_cache,
        )
