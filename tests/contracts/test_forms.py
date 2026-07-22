from __future__ import annotations

import pytest
from pydantic import ValidationError

from nope.contracts.enums import ATSKind
from nope.contracts.forms import ApplicationQuestion, FieldMapping, FormMap

pytestmark = pytest.mark.offline

SHA = "b" * 64


def question(question_id: str = "question-1") -> ApplicationQuestion:
    return ApplicationQuestion(
        question_id=question_id,
        application_id="application-1",
        stable_key="first_name",
        label="First name",
        help_text=None,
        kind="text",
        required=True,
        semantic_key="identity.first_name",
        sensitive=False,
        form_signature=SHA,
    )


def test_mapping_must_reference_a_question_in_the_same_form() -> None:
    mapping = FieldMapping(
        mapping_id="mapping-1",
        question_id="missing-question",
        locator_key="input[name=first_name]",
        semantic_key="identity.first_name",
        source="deterministic",
        confidence=1.0,
        answer_id=None,
    )

    with pytest.raises(ValidationError, match="unknown form question"):
        FormMap(
            application_id="application-1",
            ats_kind=ATSKind.ASHBY,
            form_signature=SHA,
            questions=(question(),),
            mappings=(mapping,),
        )


def test_unknown_required_ids_must_be_real_questions() -> None:
    with pytest.raises(ValidationError, match="unknown-required"):
        FormMap(
            application_id="application-1",
            ats_kind=ATSKind.LEVER,
            form_signature=SHA,
            questions=(question(),),
            mappings=(),
            unknown_required_question_ids=("missing-question",),
        )
