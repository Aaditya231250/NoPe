from __future__ import annotations

import pytest

from nope.observability.logging import redact_event
from nope.observability.redaction import redact_by_class, redact_mapping

pytestmark = pytest.mark.offline


def test_structured_log_processor_redacts_nested_secrets() -> None:
    event = {
        "event": "policy failure",
        "candidate": {"email": "candidate@example.test", "role": "engineer"},
        "authorization_answer": "yes",
    }

    processed = redact_event(None, "info", event)

    rendered = str(processed)
    assert "candidate@example.test" not in rendered
    assert "authorization_answer': 'yes" not in rendered
    assert processed["candidate"]["role"] == "engineer"


def test_redaction_is_stable_but_class_scoped() -> None:
    first = redact_by_class("Asian", classification="demographic", sensitive=True)
    second = redact_by_class("Asian", classification="demographic", sensitive=True)
    other = redact_by_class("Asian", classification="authorization", sensitive=True)

    assert first == second
    assert first != other
    assert "Asian" not in str(first)


def test_non_sensitive_mapping_preserves_public_values() -> None:
    assert redact_mapping({"role": "engineer", "score": 0.9}) == {
        "role": "engineer",
        "score": 0.9,
    }


def test_untrusted_redaction_class_cannot_leak_through_the_marker() -> None:
    marker = redact_by_class(
        "private value",
        classification="class-name-contains-private-value",
        sensitive=True,
    )

    assert "private" not in str(marker)
    assert str(marker).startswith("[REDACTED:sensitive:")


def test_candidate_paths_prompts_and_failed_values_never_enter_logs() -> None:
    raw_values = (
        "Alex",
        "/Users/candidate/private/resume.pdf",
        "Tell the model my private fact",
        "exact failed answer",
    )
    processed = redact_event(
        None,
        "info",
        {
            "preferred_name": raw_values[0],
            "source_path": raw_values[1],
            "prompt": raw_values[2],
            "observed_value": raw_values[3],
            "company_name": "Public Fixture Co",
        },
    )

    rendered = str(processed)
    assert all(value not in rendered for value in raw_values)
    assert processed["company_name"] == "Public Fixture Co"
