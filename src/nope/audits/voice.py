from __future__ import annotations

from nope.audits.models import AuditFinding, ScoreAudit
from nope.contracts.candidate import VoiceProfile
from nope.contracts.enums import GuardrailClass, GuardrailReasonCode
from nope.voice import AiMarkerLinter

_FINDING_PENALTIES = {
    "banned_phrase": 0.50,
    "generic_praise": 0.25,
    "unsupported_superlative": 0.25,
    "job_description_restatement": 0.25,
    "answer_similarity": 0.25,
    "repeated_opening": 0.15,
    "repeated_closing": 0.15,
    "excessive_em_dash": 0.05,
}
_COVER_LETTER_BOILERPLATE = (
    "dear hiring manager",
    "to whom it may concern",
    "thank you for considering my application",
    "sincerely",
    "best regards",
)


class VoiceCritic:
    def audit(
        self,
        *,
        answer: str,
        profile: VoiceProfile,
        minimum_score: float,
        previous_answers: tuple[str, ...],
        reference_text: str | None,
    ) -> ScoreAudit:
        report = AiMarkerLinter(banned_phrases=profile.banned_phrases).lint(
            answer,
            reference_text=reference_text,
            previous_answers=previous_answers,
        )
        boilerplate = tuple(
            phrase
            for phrase in _COVER_LETTER_BOILERPLATE
            if phrase in answer.casefold()
        )
        penalty = sum(_FINDING_PENALTIES.get(item.rule_id, 0.10) for item in report.findings)
        penalty += 0.50 * len(boilerplate)
        score = max(0.0, 1.0 - penalty)
        passed = score >= minimum_score
        finding = AuditFinding(
            guardrail_id="quality.answer_threshold",
            guardrail_class=GuardrailClass.QUALITY_THRESHOLD,
            reason_code=GuardrailReasonCode.VOICE_SCORE_BELOW_POLICY,
            passed=passed,
            observed_value={
                "voice_score": score,
                "finding_rule_ids": [
                    *(item.rule_id for item in report.findings),
                    *("cover_letter_boilerplate" for _ in boilerplate),
                ],
                "matched_text": [
                    *(item.matched_text for item in report.findings),
                    *boilerplate,
                ],
            },
            required_value={"minimum_voice_score": minimum_score},
            detail=(
                "Draft meets the frozen voice threshold."
                if passed
                else "Draft contains banned, generic, repetitive, or boilerplate language."
            ),
        )
        return ScoreAudit(score=score, finding=finding)
