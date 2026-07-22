from __future__ import annotations

import pytest

from nope.contracts.enums import GuardrailReasonCode
from nope.runtime.guardrails import (
    GUARDRAIL_REASON_REGISTRY_VERSION,
    GUARDRAIL_REGISTRY,
    IMMUTABLE_GUARDRAILS,
    guardrail_definition,
)

pytestmark = pytest.mark.offline


def test_registry_ids_are_unique() -> None:
    identifiers = [guardrail.guardrail_id for guardrail in GUARDRAIL_REGISTRY]
    assert len(identifiers) == len(set(identifiers))


def test_immutable_safety_guardrails_can_never_be_relaxed() -> None:
    assert IMMUTABLE_GUARDRAILS
    assert all(guardrail.relaxation == "never" for guardrail in IMMUTABLE_GUARDRAILS)


def test_release_quality_change_requires_new_release() -> None:
    threshold = guardrail_definition("quality.answer_threshold")
    assert threshold.relaxation == "new_release_only"


def test_unknown_guardrail_fails_closed() -> None:
    with pytest.raises(KeyError, match="unknown guardrail"):
        guardrail_definition("not.registered")


def test_reason_code_registry_is_versioned_and_unique() -> None:
    values = [reason.value for reason in GuardrailReasonCode]
    assert GUARDRAIL_REASON_REGISTRY_VERSION == "1.1"
    assert len(values) == len(set(values))
