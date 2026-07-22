from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from nope.voice.profile import DEFAULT_BANNED_PHRASES


class LintSeverity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class LintFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    rule_id: str
    severity: LintSeverity
    message: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    matched_text: str


class LintReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    text: str
    findings: tuple[LintFinding, ...]
    passed: bool


_GENERIC_PHRASES = (
    "I would be thrilled to join",
    "I believe I would be a great fit",
    "your esteemed organization",
    "unique opportunity",
    "exciting opportunity",
    "make a meaningful impact",
)
_UNSUPPORTED_SUPERLATIVES = (
    "best-in-class",
    "world-class",
    "industry-leading",
    "unparalleled",
    "revolutionary",
)
_TOKEN = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?")


class AiMarkerLinter:
    """High-precision style linting for authenticity, not AI-detector evasion."""

    def __init__(self, *, banned_phrases: tuple[str, ...] = DEFAULT_BANNED_PHRASES) -> None:
        self._banned_phrases = banned_phrases

    def lint(
        self,
        text: str,
        *,
        reference_text: str | None = None,
        previous_answers: tuple[str, ...] = (),
    ) -> LintReport:
        findings: list[LintFinding] = []
        findings.extend(
            _phrase_findings(
                text,
                self._banned_phrases,
                "banned_phrase",
                LintSeverity.ERROR,
            )
        )
        findings.extend(
            _phrase_findings(text, _GENERIC_PHRASES, "generic_praise", LintSeverity.WARNING)
        )
        findings.extend(
            _phrase_findings(
                text,
                _UNSUPPORTED_SUPERLATIVES,
                "unsupported_superlative",
                LintSeverity.WARNING,
            )
        )
        findings.extend(_em_dash_findings(text))
        findings.extend(_repeated_boundary_findings(text, previous_answers))
        if reference_text is not None and _shingle_similarity(text, reference_text) >= 0.65:
            findings.append(
                LintFinding(
                    rule_id="job_description_restatement",
                    severity=LintSeverity.WARNING,
                    message="answer substantially restates the supplied reference text",
                    start=0,
                    end=len(text),
                    matched_text=text,
                )
            )
        for prior in previous_answers:
            if _shingle_similarity(text, prior) >= 0.80:
                findings.append(
                    LintFinding(
                        rule_id="answer_similarity",
                        severity=LintSeverity.WARNING,
                        message="answer is highly similar to an earlier answer",
                        start=0,
                        end=len(text),
                        matched_text=text,
                    )
                )
                break

        ordered = tuple(sorted(findings, key=lambda finding: (finding.start, finding.rule_id)))
        return LintReport(
            text=text,
            findings=ordered,
            passed=not any(finding.severity is LintSeverity.ERROR for finding in ordered),
        )


def _phrase_findings(
    text: str,
    phrases: tuple[str, ...],
    rule_id: str,
    severity: LintSeverity,
) -> list[LintFinding]:
    findings: list[LintFinding] = []
    for phrase in phrases:
        pattern = re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.IGNORECASE)
        for match in pattern.finditer(text):
            findings.append(
                LintFinding(
                    rule_id=rule_id,
                    severity=severity,
                    message=f"replace high-risk stock phrase: {phrase!r}",
                    start=match.start(),
                    end=match.end(),
                    matched_text=match.group(0),
                )
            )
    return findings


def _em_dash_findings(text: str) -> list[LintFinding]:
    words = len(_TOKEN.findall(text))
    allowed = max(1, words // 100)
    positions = [match for match in re.finditer("—", text)]
    return [
        LintFinding(
            rule_id="excessive_em_dash",
            severity=LintSeverity.WARNING,
            message="answer uses em dashes more often than the voice specification allows",
            start=match.start(),
            end=match.end(),
            matched_text=match.group(0),
        )
        for match in positions[allowed:]
    ]


def _repeated_boundary_findings(
    text: str,
    previous_answers: tuple[str, ...],
) -> list[LintFinding]:
    tokens = list(_TOKEN.finditer(text))
    if len(tokens) < 8:
        return []
    normalized = [token.group(0).casefold() for token in tokens]
    findings: list[LintFinding] = []
    for prior in previous_answers:
        prior_tokens = [token.casefold() for token in _TOKEN.findall(prior)]
        if len(prior_tokens) < 8:
            continue
        if normalized[:6] == prior_tokens[:6] and not any(
            finding.rule_id == "repeated_opening" for finding in findings
        ):
            findings.append(
                LintFinding(
                    rule_id="repeated_opening",
                    severity=LintSeverity.WARNING,
                    message="answer repeats the opening of an earlier answer",
                    start=tokens[0].start(),
                    end=tokens[5].end(),
                    matched_text=text[tokens[0].start() : tokens[5].end()],
                )
            )
        if normalized[-6:] == prior_tokens[-6:] and not any(
            finding.rule_id == "repeated_closing" for finding in findings
        ):
            findings.append(
                LintFinding(
                    rule_id="repeated_closing",
                    severity=LintSeverity.WARNING,
                    message="answer repeats the closing of an earlier answer",
                    start=tokens[-6].start(),
                    end=tokens[-1].end(),
                    matched_text=text[tokens[-6].start() : tokens[-1].end()],
                )
            )
    return findings


def _shingle_similarity(left: str, right: str, *, size: int = 3) -> float:
    left_tokens = [token.casefold() for token in _TOKEN.findall(left)]
    right_tokens = [token.casefold() for token in _TOKEN.findall(right)]
    if len(left_tokens) < 25 or len(right_tokens) < 25:
        return 0.0
    left_shingles = set(zip(*(left_tokens[index:] for index in range(size)), strict=False))
    right_shingles = set(zip(*(right_tokens[index:] for index in range(size)), strict=False))
    union = left_shingles | right_shingles
    if not union:
        return 0.0
    return len(left_shingles & right_shingles) / len(union)
