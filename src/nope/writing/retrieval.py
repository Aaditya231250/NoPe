from __future__ import annotations

import re

from nope.contracts.candidate import CandidateFact
from nope.contracts.research import ResearchEvidence
from nope.writing.models import (
    ClassifiedQuestion,
    EvidenceBundle,
    QuestionCategory,
    WritingPolicy,
    WritingQuestion,
)

_TOKEN = re.compile(r"[a-z0-9]+")
_GLOBAL_ALLOWED_USES = frozenset(
    {"*", "all", "writing", "application", "application_answer", "application_answers"}
)


class EvidenceRetriever:
    """Select only sufficiently verified evidence before a prompt is constructed."""

    def retrieve(
        self,
        *,
        question: WritingQuestion,
        classification: ClassifiedQuestion,
        candidate_facts: tuple[CandidateFact, ...],
        company_evidence: tuple[ResearchEvidence, ...],
        policy: WritingPolicy,
    ) -> EvidenceBundle:
        context_tokens = _tokens(
            " ".join(
                value
                for value in (
                    question.label,
                    question.help_text or "",
                    question.role_family or "",
                    question.company_name or "",
                    classification.intent,
                )
                if value
            )
        )
        facts = [
            fact
            for fact in candidate_facts
            if _fact_is_eligible(fact, classification.intent, policy)
            and (
                classification.category is QuestionCategory.OPEN_ENDED
                or _fact_relevance(fact, context_tokens) > 0
            )
        ]
        facts.sort(
            key=lambda fact: (
                -_fact_relevance(fact, context_tokens),
                -fact.confidence,
                fact.fact_id,
            )
        )
        evidence = [
            item
            for item in company_evidence
            if item.confidence >= policy.minimum_company_evidence_confidence
            and (question.company_id is None or item.company_id == question.company_id)
        ]
        evidence.sort(
            key=lambda item: (
                -_evidence_relevance(item, context_tokens),
                -item.confidence,
                item.evidence_id,
            )
        )
        return EvidenceBundle(
            candidate_facts=tuple(facts[: policy.maximum_candidate_facts]),
            company_evidence=tuple(evidence[: policy.maximum_company_evidence]),
        )


def accepted_fact_phrasings(fact: CandidateFact) -> tuple[str, ...]:
    return tuple(dict.fromkeys((fact.claim, *fact.approved_phrasings)))


def fact_allowed_for_intent(fact: CandidateFact, intent: str) -> bool:
    normalized = {item.casefold() for item in fact.allowed_uses}
    return bool(normalized.intersection(_GLOBAL_ALLOWED_USES)) or intent.casefold() in normalized


def _fact_is_eligible(fact: CandidateFact, intent: str, policy: WritingPolicy) -> bool:
    return (
        fact.verified
        and fact.confidence >= policy.minimum_candidate_fact_confidence
        and bool(fact.source_refs)
        and fact_allowed_for_intent(fact, intent)
        and not _sensitivity_requires_policy(fact.sensitivity)
        and bool(accepted_fact_phrasings(fact))
    )


def _sensitivity_requires_policy(value: str) -> bool:
    normalized = value.casefold().replace("-", "_").replace(" ", "_")
    return any(
        marker in normalized
        for marker in (
            "authorization",
            "citizenship",
            "confidential",
            "contact",
            "demographic",
            "disability",
            "ethnicity",
            "gender",
            "legal",
            "private",
            "race",
            "salary",
            "sponsorship",
            "veteran",
        )
    )


def _fact_relevance(fact: CandidateFact, context_tokens: frozenset[str]) -> int:
    fact_tokens = _tokens(" ".join((fact.category, fact.claim, *fact.tags)))
    return len(fact_tokens.intersection(context_tokens))


def _evidence_relevance(evidence: ResearchEvidence, context_tokens: frozenset[str]) -> int:
    evidence_tokens = _tokens(f"{evidence.topic} {evidence.claim}")
    return len(evidence_tokens.intersection(context_tokens))


def _tokens(value: str) -> frozenset[str]:
    return frozenset(_TOKEN.findall(value.casefold()))
