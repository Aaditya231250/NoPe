from __future__ import annotations

import pytest

from nope.voice.lint import AiMarkerLinter, LintSeverity

pytestmark = pytest.mark.offline


def test_banned_phrase_is_case_insensitive_error_with_exact_span() -> None:
    text = "I AM PASSIONATE ABOUT reliable systems because I like measuring failures."

    report = AiMarkerLinter().lint(text)

    finding = next(item for item in report.findings if item.rule_id == "banned_phrase")
    assert finding.severity is LintSeverity.ERROR
    assert text[finding.start : finding.end] == finding.matched_text
    assert report.passed is False


def test_conservative_warnings_do_not_claim_ai_generation_or_fail_report() -> None:
    text = "This is an exciting opportunity to join a world-class team."

    report = AiMarkerLinter().lint(text)

    assert {finding.rule_id for finding in report.findings} == {
        "generic_praise",
        "unsupported_superlative",
    }
    assert report.passed is True
    assert all("AI-generated" not in finding.message for finding in report.findings)


def test_excessive_em_dashes_are_reported_conservatively() -> None:
    report = AiMarkerLinter().lint("I built it—then tested it—and fixed it.")
    findings = [item for item in report.findings if item.rule_id == "excessive_em_dash"]
    assert len(findings) == 1


def test_long_reference_restatement_and_prior_similarity_are_detected() -> None:
    text = (
        "I built a deterministic event processor and measured every queue transition under "
        "repeatable load. The fixture recorded retries, ordering, latency, and final outcomes "
        "without public network access. I changed the backpressure rule after the first test "
        "showed that processing stalled when the local consumer fell behind the producer."
    )

    report = AiMarkerLinter().lint(text, reference_text=text, previous_answers=(text,))

    assert {finding.rule_id for finding in report.findings} >= {
        "job_description_restatement",
        "answer_similarity",
    }


def test_short_shared_phrase_does_not_trigger_similarity() -> None:
    report = AiMarkerLinter().lint(
        "I built a cache.",
        reference_text="I built a cache.",
        previous_answers=("I built a cache.",),
    )
    assert report.findings == ()


def test_repeated_opening_and_closing_are_reported_without_ai_claim() -> None:
    text = (
        "I built the system by starting from a deterministic queue. "
        "The middle describes this fixture. I then measured every failure before changing it."
    )
    prior = (
        "I built the system by starting from a deterministic queue. "
        "The middle is completely different. I then measured every failure before changing it."
    )

    report = AiMarkerLinter().lint(text, previous_answers=(prior,))

    assert {finding.rule_id for finding in report.findings} >= {
        "repeated_opening",
        "repeated_closing",
    }
