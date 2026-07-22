from __future__ import annotations

from nope.contracts.candidate import VoiceProfile
from nope.writing._hashing import canonical_sha256
from nope.writing.models import (
    AnswerPlan,
    ClassifiedQuestion,
    EvidenceBundle,
    WritingPolicy,
    WritingQuestion,
)
from nope.writing.retrieval import accepted_fact_phrasings


class AnswerPlanner:
    """Build a deterministic evidence envelope; it never invents bridge facts."""

    def plan(
        self,
        *,
        question: WritingQuestion,
        classification: ClassifiedQuestion,
        evidence: EvidenceBundle,
        voice_profile: VoiceProfile,
        policy: WritingPolicy,
    ) -> AnswerPlan:
        candidate_phrasings = tuple(
            phrasing
            for fact in evidence.candidate_facts
            for phrasing in accepted_fact_phrasings(fact)
        )
        company_phrasings = tuple(item.claim for item in evidence.company_evidence)
        evidence_sha256 = canonical_sha256(
            {
                "intent": classification.intent,
                "candidate_facts": evidence.candidate_facts,
                "company_evidence": evidence.company_evidence,
            }
        )
        return AnswerPlan(
            intent=classification.intent,
            category=classification.category,
            candidate_release_id=voice_profile.candidate_release_id,
            policy_sha256=policy.policy_sha256,
            candidate_facts=evidence.candidate_facts,
            company_evidence=evidence.company_evidence,
            allowed_candidate_phrasings=tuple(dict.fromkeys(candidate_phrasings)),
            allowed_company_phrasings=tuple(dict.fromkeys(company_phrasings)),
            banned_phrases=voice_profile.banned_phrases,
            preferred_patterns=voice_profile.preferred_patterns,
            minimum_characters=question.minimum_characters,
            maximum_characters=question.maximum_characters,
            required=question.required,
            evidence_sha256=evidence_sha256,
        )
