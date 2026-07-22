from __future__ import annotations

import re
from collections.abc import Mapping

from nope.audits.models import AuditFinding, TruthAudit
from nope.contracts.candidate import CandidateFact
from nope.contracts.enums import ClaimType, GuardrailClass, GuardrailReasonCode
from nope.contracts.research import ResearchEvidence
from nope.contracts.writing import GroundedClaim
from nope.writing.models import AnswerPlan, DraftClaim, StructuredDraft, WritingPolicy
from nope.writing.retrieval import accepted_fact_phrasings, fact_allowed_for_intent

_FACTUAL_MARKER = re.compile(
    r"\b(?:I|we)\s+(?:built|implemented|designed|developed|tested|measured|led|owned|"
    r"worked|created|deployed|reduced|improved|extended|debugged)\b|\b\d+(?:\.\d+)?%?\b",
    re.IGNORECASE,
)
_SAFE_SUBJECTIVE_SPAN = re.compile(
    r"^(?:I\s+(?:want|would|hope|prefer|value|like|think|see|am interested|am curious)|"
    r"The part .+ interests me|This (?:role|work|problem) interests me|"
    r"That is why|This seems|My approach would)\b",
    re.IGNORECASE,
)
_ALPHANUMERIC = re.compile(r"[A-Za-z0-9]")


class TruthCritic:
    """Validate exact spans and provenance without asking a model to judge another model."""

    def audit(
        self,
        *,
        draft: StructuredDraft,
        plan: AnswerPlan,
        policy: WritingPolicy,
    ) -> TruthAudit:
        facts = {fact.fact_id: fact for fact in plan.candidate_facts}
        evidence = {item.evidence_id: item for item in plan.company_evidence}
        valid_claims: list[GroundedClaim] = []
        structurally_covered: set[int] = set()
        truth_covered: set[int] = set()
        unsupported: list[str] = []
        unverified: list[str] = []
        previous_end = 0

        for claim in draft.claims:
            structural_error = _structural_error(draft.answer, claim, previous_end)
            if structural_error is not None:
                unsupported.append(structural_error)
                continue
            previous_end = claim.end_offset
            structurally_covered.update(range(claim.start_offset, claim.end_offset))
            accepted, provenance_errors = self._validate_provenance(
                claim=claim,
                intent=plan.intent,
                facts=facts,
                evidence=evidence,
                policy=policy,
            )
            unverified.extend(provenance_errors)
            if not accepted:
                continue
            if claim.claim_type in {ClaimType.INTERPRETATION, ClaimType.MOTIVATION} and (
                _FACTUAL_MARKER.search(claim.claim_text)
                or _contains_known_factual_phrasing(claim.claim_text, facts, evidence)
                or not _SAFE_SUBJECTIVE_SPAN.search(claim.claim_text.strip())
            ):
                unsupported.append(
                    f"factual text mislabeled as {claim.claim_type.value}: {claim.claim_text!r}"
                )
                continue
            valid_claims.append(
                GroundedClaim(
                    claim_id=claim.claim_id,
                    claim_text=claim.claim_text,
                    start_offset=claim.start_offset,
                    end_offset=claim.end_offset,
                    claim_type=claim.claim_type,
                    candidate_fact_ids=claim.candidate_fact_ids,
                    company_evidence_ids=claim.company_evidence_ids,
                    confidence=claim.confidence,
                )
            )
            truth_covered.update(range(claim.start_offset, claim.end_offset))

        uncovered = [
            index
            for index, character in enumerate(draft.answer)
            if _ALPHANUMERIC.match(character) and index not in structurally_covered
        ]
        if uncovered:
            unsupported.append(_uncovered_excerpt(draft.answer, uncovered[0]))

        prohibited = _prohibited_phrasings(draft.answer, facts)
        unsupported.extend(f"prohibited candidate phrasing: {value!r}" for value in prohibited)
        unsupported_values = tuple(dict.fromkeys(unsupported))
        unverified_values = tuple(dict.fromkeys(unverified))
        evidence_ids = tuple(
            sorted(
                {
                    *(
                        source
                        for claim in valid_claims
                        for fact_id in claim.candidate_fact_ids
                        for source in facts[fact_id].source_refs
                    ),
                    *(item for claim in valid_claims for item in claim.company_evidence_ids),
                }
            )
        )
        factual_positions = [
            index for index, character in enumerate(draft.answer) if _ALPHANUMERIC.match(character)
        ]
        score = (
            0.0
            if not factual_positions
            else len(set(factual_positions).intersection(truth_covered)) / len(factual_positions)
        )
        unsupported_finding = AuditFinding(
            guardrail_id="truth.no_fabricated_candidate_claims",
            guardrail_class=GuardrailClass.IMMUTABLE_SAFETY,
            reason_code=GuardrailReasonCode.ANSWER_UNSUPPORTED_CLAIM,
            passed=not unsupported_values,
            observed_value={"unsupported_claims": list(unsupported_values)},
            required_value={"unsupported_claims": []},
            detail=(
                "Every alphanumeric answer span has exact typed provenance."
                if not unsupported_values
                else "The draft contains uncovered, malformed, mislabeled, or prohibited text."
            ),
            evidence_ids=evidence_ids,
        )
        verification_finding = AuditFinding(
            guardrail_id="truth.no_fabricated_candidate_claims",
            guardrail_class=GuardrailClass.IMMUTABLE_SAFETY,
            reason_code=GuardrailReasonCode.ANSWER_UNVERIFIED_FACT,
            passed=not unverified_values,
            observed_value={"unverified_fact_or_evidence_ids": list(unverified_values)},
            required_value={"unverified_fact_or_evidence_ids": []},
            detail=(
                "Every referenced fact/evidence item meets verification and use policy."
                if not unverified_values
                else "At least one claim references unknown, insufficient, or disallowed evidence."
            ),
            evidence_ids=evidence_ids,
        )
        return TruthAudit(
            score=score,
            valid_claims=tuple(valid_claims),
            unsupported_claims=unsupported_values,
            unverified_ids=unverified_values,
            findings=(unsupported_finding, verification_finding),
        )

    def _validate_provenance(
        self,
        *,
        claim: DraftClaim,
        intent: str,
        facts: Mapping[str, CandidateFact],
        evidence: Mapping[str, ResearchEvidence],
        policy: WritingPolicy,
    ) -> tuple[bool, tuple[str, ...]]:
        if claim.claim_type is ClaimType.CANDIDATE_FACT:
            if len(claim.candidate_fact_ids) != 1 or claim.company_evidence_ids:
                return False, (f"claim:{claim.claim_id}:candidate_evidence_shape",)
            fact_id = claim.candidate_fact_ids[0]
            fact = facts.get(fact_id)
            if fact is None:
                return False, (fact_id,)
            eligible = (
                fact.verified
                and fact.confidence >= policy.minimum_candidate_fact_confidence
                and bool(fact.source_refs)
                and fact_allowed_for_intent(fact, intent)
                and claim.claim_text in accepted_fact_phrasings(fact)
            )
            return eligible, () if eligible else (fact_id,)
        if claim.claim_type is ClaimType.COMPANY_FACT:
            if len(claim.company_evidence_ids) != 1 or claim.candidate_fact_ids:
                return False, (f"claim:{claim.claim_id}:company_evidence_shape",)
            evidence_id = claim.company_evidence_ids[0]
            item = evidence.get(evidence_id)
            eligible = (
                item is not None
                and item.confidence >= policy.minimum_company_evidence_confidence
                and claim.claim_text == item.claim
            )
            return eligible, () if eligible else (evidence_id,)
        if claim.candidate_fact_ids or claim.company_evidence_ids:
            return False, (f"claim:{claim.claim_id}:nonfactual_evidence_shape",)
        return True, ()


def _structural_error(answer: str, claim: DraftClaim, previous_end: int) -> str | None:
    if claim.start_offset < 0 or claim.end_offset <= claim.start_offset:
        return f"invalid claim offsets for {claim.claim_id!r}"
    if claim.start_offset < previous_end:
        return f"overlapping or unordered claim {claim.claim_id!r}"
    if claim.end_offset > len(answer):
        return f"claim {claim.claim_id!r} exceeds answer length"
    if answer[claim.start_offset : claim.end_offset] != claim.claim_text:
        return f"claim {claim.claim_id!r} does not match its exact answer span"
    return None


def _contains_known_factual_phrasing(
    text: str,
    facts: Mapping[str, CandidateFact],
    evidence: Mapping[str, ResearchEvidence],
) -> bool:
    normalized = text.casefold()
    fact_phrasings = (
        phrasing.casefold() for fact in facts.values() for phrasing in accepted_fact_phrasings(fact)
    )
    return any(phrasing and phrasing in normalized for phrasing in fact_phrasings) or any(
        item.claim.casefold() in normalized for item in evidence.values() if item.claim
    )


def _prohibited_phrasings(
    answer: str,
    facts: Mapping[str, CandidateFact],
) -> tuple[str, ...]:
    normalized = answer.casefold()
    matches = {
        phrasing
        for fact in facts.values()
        for phrasing in fact.prohibited_phrasings
        if phrasing and phrasing.casefold() in normalized
    }
    return tuple(sorted(matches, key=str.casefold))


def _uncovered_excerpt(answer: str, position: int) -> str:
    start = max(0, position - 20)
    end = min(len(answer), position + 40)
    return f"uncovered answer text near {answer[start:end]!r}"
