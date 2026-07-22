from __future__ import annotations

import re

from nope.audits.models import AuditFinding, ScoreAudit
from nope.contracts.enums import GuardrailClass, GuardrailReasonCode

_TOKEN = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?")


class SimilarityCritic:
    def audit(
        self,
        *,
        answer: str,
        previous_answers: tuple[str, ...],
        maximum_similarity: float,
    ) -> ScoreAudit:
        similarities = tuple(_shingle_similarity(answer, prior) for prior in previous_answers)
        maximum = max(similarities, default=0.0)
        passed = maximum <= maximum_similarity
        return ScoreAudit(
            score=max(0.0, 1.0 - maximum),
            finding=AuditFinding(
                guardrail_id="quality.answer_threshold",
                guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
                reason_code=GuardrailReasonCode.SIMILARITY_ABOVE_POLICY,
                passed=passed,
                observed_value={"maximum_similarity": maximum},
                required_value={"maximum_similarity": maximum_similarity},
                detail=(
                    "Draft is below the frozen answer-similarity ceiling."
                    if passed
                    else "Draft is too similar to a prior answer."
                ),
            ),
        )


def _shingle_similarity(left: str, right: str, *, size: int = 3) -> float:
    left_tokens = [token.casefold() for token in _TOKEN.findall(left)]
    right_tokens = [token.casefold() for token in _TOKEN.findall(right)]
    if len(left_tokens) < size or len(right_tokens) < size:
        return 1.0 if left_tokens == right_tokens and left_tokens else 0.0
    left_shingles = {
        tuple(left_tokens[index : index + size])
        for index in range(len(left_tokens) - size + 1)
    }
    right_shingles = {
        tuple(right_tokens[index : index + size])
        for index in range(len(right_tokens) - size + 1)
    }
    union = left_shingles | right_shingles
    return len(left_shingles & right_shingles) / len(union) if union else 0.0
