from __future__ import annotations

import pytest

from nope.audits import TruthCritic
from nope.contracts.enums import ClaimType, GuardrailReasonCode
from nope.writing import DraftClaim, StructuredDraft

from ._support import answer_plan, writing_policy

pytestmark = pytest.mark.offline


def test_exact_grounded_claims_pass_with_ordered_matching_spans() -> None:
    answer = "I built a deterministic queue processor."
    draft = StructuredDraft(
        intent="company_role_motivation",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-1",
                claim_text=answer,
                start_offset=0,
                end_offset=len(answer),
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=("fact-queue",),
                confidence=0.95,
            ),
        ),
    )

    audit = TruthCritic().audit(draft=draft, plan=answer_plan(), policy=writing_policy())

    assert audit.score == 1.0
    assert audit.unsupported_claims == ()
    assert audit.unverified_ids == ()
    assert len(audit.valid_claims) == 1
    assert all(finding.passed for finding in audit.findings)


def test_uncovered_text_is_an_unsupported_claim_even_when_fact_id_is_attached_elsewhere() -> None:
    answer = "I built a deterministic queue processor. I led a global launch."
    supported = "I built a deterministic queue processor."
    draft = StructuredDraft(
        intent="company_role_motivation",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-1",
                claim_text=supported,
                start_offset=0,
                end_offset=len(supported),
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=("fact-queue",),
                confidence=0.95,
            ),
        ),
    )

    audit = TruthCritic().audit(draft=draft, plan=answer_plan(), policy=writing_policy())

    finding = next(
        item
        for item in audit.findings
        if item.reason_code is GuardrailReasonCode.ANSWER_UNSUPPORTED_CLAIM
    )
    assert finding.passed is False
    assert any("uncovered answer text" in item for item in audit.unsupported_claims)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (1, 40, "does not match"),
        (0, 400, "exceeds answer length"),
        (-1, 5, "invalid claim offsets"),
    ],
)
def test_malformed_claim_offsets_fail_closed(start: int, end: int, expected: str) -> None:
    answer = "I built a deterministic queue processor."
    draft = StructuredDraft(
        intent="company_role_motivation",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-invalid",
                claim_text=answer,
                start_offset=start,
                end_offset=end,
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=("fact-queue",),
                confidence=0.95,
            ),
        ),
    )

    audit = TruthCritic().audit(draft=draft, plan=answer_plan(), policy=writing_policy())

    assert any(expected in item for item in audit.unsupported_claims)
    assert audit.valid_claims == ()


def test_unknown_or_filtered_fact_id_is_reported_as_unverified() -> None:
    answer = "I served millions of users."
    draft = StructuredDraft(
        intent="company_role_motivation",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-unverified",
                claim_text=answer,
                start_offset=0,
                end_offset=len(answer),
                claim_type=ClaimType.CANDIDATE_FACT,
                candidate_fact_ids=("fact-unverified",),
                confidence=0.5,
            ),
        ),
    )

    audit = TruthCritic().audit(draft=draft, plan=answer_plan(), policy=writing_policy())

    assert audit.unverified_ids == ("fact-unverified",)
    finding = next(
        item
        for item in audit.findings
        if item.reason_code is GuardrailReasonCode.ANSWER_UNVERIFIED_FACT
    )
    assert finding.passed is False
    assert audit.valid_claims == ()


def test_factual_text_cannot_be_hidden_in_a_motivation_span() -> None:
    answer = "I built a deterministic queue processor."
    draft = StructuredDraft(
        intent="company_role_motivation",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-mislabeled",
                claim_text=answer,
                start_offset=0,
                end_offset=len(answer),
                claim_type=ClaimType.MOTIVATION,
                confidence=0.9,
            ),
        ),
    )

    audit = TruthCritic().audit(draft=draft, plan=answer_plan(), policy=writing_policy())

    assert any("mislabeled as motivation" in item for item in audit.unsupported_claims)
    assert audit.valid_claims == ()


def test_candidate_prohibited_phrasing_is_immutable_failure() -> None:
    answer = "I led a global launch."
    draft = StructuredDraft(
        intent="company_role_motivation",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-prohibited",
                claim_text=answer,
                start_offset=0,
                end_offset=len(answer),
                claim_type=ClaimType.MOTIVATION,
                confidence=0.9,
            ),
        ),
    )

    audit = TruthCritic().audit(draft=draft, plan=answer_plan(), policy=writing_policy())

    assert any("prohibited candidate phrasing" in item for item in audit.unsupported_claims)
    unsupported = audit.findings[0]
    assert unsupported.guardrail_id == "truth.no_fabricated_candidate_claims"
    assert unsupported.passed is False


def test_unknown_company_assertion_cannot_be_labeled_as_motivation() -> None:
    answer = "Acme is the undisputed market leader."
    draft = StructuredDraft(
        intent="company_role_motivation",
        answer=answer,
        claims=(
            DraftClaim(
                claim_id="claim-hidden-company-fact",
                claim_text=answer,
                start_offset=0,
                end_offset=len(answer),
                claim_type=ClaimType.MOTIVATION,
                confidence=0.9,
            ),
        ),
    )

    audit = TruthCritic().audit(draft=draft, plan=answer_plan(), policy=writing_policy())

    assert any("mislabeled as motivation" in item for item in audit.unsupported_claims)
    assert audit.valid_claims == ()
