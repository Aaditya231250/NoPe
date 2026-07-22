from __future__ import annotations

import hashlib
import json

from nope.contracts.gateway import ModelRequest
from nope.contracts.runtime import RuntimeCapabilities
from nope.ports.model import ModelGateway
from nope.writing.cache import WritingDraftCache
from nope.writing.models import (
    AnswerPlan,
    DraftArtifact,
    StructuredDraft,
    WritingQuestion,
)


class ApplicationWriter:
    """Make exactly one typed model call for a cache miss; never rewrite or retry."""

    def __init__(
        self,
        gateway: ModelGateway,
        *,
        cache: WritingDraftCache | None = None,
    ) -> None:
        self._gateway = gateway
        self._cache = cache

    async def draft(
        self,
        *,
        call_id: str,
        run_id: str,
        question: WritingQuestion,
        plan: AnswerPlan,
        capabilities: RuntimeCapabilities,
    ) -> DraftArtifact:
        prompt = build_prompt(question=question, plan=plan)
        prompt_sha256 = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if self._cache is not None:
            cached = self._cache.get(prompt_sha256)
            if cached is not None:
                return DraftArtifact(
                    draft=cached,
                    prompt_sha256=prompt_sha256,
                    model_call_id=None,
                    from_writing_cache=True,
                )
        request = ModelRequest(
            call_id=call_id,
            run_id=run_id,
            reason="grounded_application_writing",
            prompt=prompt,
            prompt_sha256=prompt_sha256,
            related_application_id=question.application_id,
            capabilities=capabilities,
        )
        result = await self._gateway.generate_structured(request, StructuredDraft)
        if self._cache is not None:
            self._cache.put(prompt_sha256, result.data)
        return DraftArtifact(
            draft=result.data,
            prompt_sha256=prompt_sha256,
            model_call_id=call_id,
            from_writing_cache=False,
        )


def build_prompt(*, question: WritingQuestion, plan: AnswerPlan) -> str:
    """Serialize a closed evidence envelope with stable ordering for audit and cache keys."""

    payload = {
        "question": {
            "label": question.label,
            "help_text": question.help_text,
            "company_name": question.company_name,
            "company_id": question.company_id,
            "role_family": question.role_family,
            "required": question.required,
            "minimum_characters": question.minimum_characters,
            "maximum_characters": question.maximum_characters,
        },
        "plan": {
            "intent": plan.intent,
            "category": plan.category,
            "candidate_release_id": plan.candidate_release_id,
            "policy_sha256": plan.policy_sha256,
            "evidence_sha256": plan.evidence_sha256,
            "candidate_facts": [
                {
                    "fact_id": fact.fact_id,
                    "allowed_phrasings": [fact.claim, *fact.approved_phrasings],
                    "source_refs": fact.source_refs,
                    "confidence": fact.confidence,
                }
                for fact in plan.candidate_facts
            ],
            "company_evidence": [
                {
                    "evidence_id": item.evidence_id,
                    "allowed_phrasing": item.claim,
                    "source_url": item.source_url,
                    "confidence": item.confidence,
                }
                for item in plan.company_evidence
            ],
            "banned_phrases": plan.banned_phrases,
            "preferred_patterns": plan.preferred_patterns,
        },
    }
    evidence_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return (
        "Write one concise application-form answer as strict StructuredDraft JSON.\n"
        "Use only exact candidate/company factual phrasings present in EVIDENCE_JSON. "
        "Do not paraphrase, combine, inflate, or add a factual claim.\n"
        "Every alphanumeric answer character must belong to one ordered, non-overlapping claim "
        "span. Candidate/company facts need their exact IDs. Motivation and interpretation spans "
        "must contain no hidden factual claim. Offsets are Python string indices over answer.\n"
        "Use active, plain English. Avoid generic cover-letter framing, praise, superlatives, "
        "job-description restatement, and banned phrases. Do not add greetings or closings.\n"
        "Return one draft only. Do not propose rewrites or alternatives.\n"
        f"EVIDENCE_JSON={evidence_json}"
    )
