from __future__ import annotations

import pytest

from nope.writing import QuestionCategory, QuestionClassifier

from ._support import writing_question

pytestmark = pytest.mark.offline


@pytest.mark.parametrize(
    ("label", "category", "model_allowed"),
    [
        ("Will you need visa sponsorship?", QuestionCategory.UNKNOWN_SENSITIVE, False),
        ("What is your email address?", QuestionCategory.IMMUTABLE_PROFILE, False),
        ("Why do you want to join us?", QuestionCategory.COMPANY_SPECIFIC, True),
        ("Describe a difficult technical project", QuestionCategory.REUSABLE_PROJECT, True),
        ("How does your backend experience fit?", QuestionCategory.REUSABLE_ROLE_FAMILY, True),
        ("Anything else?", QuestionCategory.OPEN_ENDED, True),
    ],
)
def test_question_taxonomy_is_deterministic_and_fail_closed(
    label: str,
    category: QuestionCategory,
    model_allowed: bool,
) -> None:
    result = QuestionClassifier().classify(writing_question(label=label))

    assert result.category is category
    assert result.model_allowed is model_allowed
    assert result.sensitive is (category is QuestionCategory.UNKNOWN_SENSITIVE)


def test_sensitive_marker_in_help_text_cannot_be_hidden_by_generic_label() -> None:
    result = QuestionClassifier().classify(
        writing_question(label="Additional details", help_text="Explain your work authorization")
    )

    assert result.category is QuestionCategory.UNKNOWN_SENSITIVE
    assert result.model_allowed is False
