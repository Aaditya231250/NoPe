from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nope.contracts.candidate import CandidateFact
from nope.voice.exemplars import ExemplarLoadError, ExemplarQuery, ExemplarStore
from nope.voice.profile import (
    AnswerDraft,
    ApprovalAttestation,
    ApprovedAnswer,
    CalibrationIntent,
    approve_answer,
)

pytestmark = pytest.mark.offline


def _answer(
    answer_id: str,
    intent: CalibrationIntent,
    *,
    tags: tuple[str, ...],
    roles: tuple[str, ...],
) -> ApprovedAnswer:
    fact = CandidateFact(
        fact_id="fact-fixture",
        category="project",
        claim="Built a fixture",
        source_refs=("evidence-fixture",),
        verified=True,
        confidence=1.0,
        allowed_uses=frozenset({"application"}),
        sensitivity="public_fixture",
    )
    return approve_answer(
        AnswerDraft(
            answer_id=answer_id,
            intent=intent,
            question="Synthetic question?",
            answer=f"I built a deterministic {answer_id} fixture.",
            candidate_fact_ids=(fact.fact_id,),
            tags=tags,
            role_families=roles,
        ),
        attestation=ApprovalAttestation(
            approver_id="synthetic-candidate",
            candidate_confirmed_exact_text=True,
            approved_at=datetime(2026, 7, 22, tzinfo=UTC),
        ),
        candidate_facts={fact.fact_id: fact},
    )


def test_retrieval_scores_intent_role_and_tags_deterministically() -> None:
    project = _answer(
        "answer-b",
        CalibrationIntent.PROJECT,
        tags=("distributed", "backend"),
        roles=("infrastructure",),
    )
    role = _answer(
        "answer-a",
        CalibrationIntent.ROLE,
        tags=("backend",),
        roles=("infrastructure",),
    )
    store = ExemplarStore((role, project))

    matches = store.retrieve(
        ExemplarQuery(
            intent=CalibrationIntent.PROJECT,
            tags=frozenset({"backend", "distributed"}),
            role_family="Infrastructure",
            maximum_results=2,
        )
    )

    assert tuple(match.exemplar.answer_id for match in matches) == ("answer-b", "answer-a")
    assert matches[0].score == 16
    assert matches[1].score == 6


def test_retrieval_omits_irrelevant_exemplars() -> None:
    store = ExemplarStore(
        (_answer("answer-a", CalibrationIntent.ROLE, tags=("backend",), roles=("infra",)),)
    )
    assert store.retrieve(ExemplarQuery(intent=CalibrationIntent.COMPANY)) == ()


def test_json_corpus_loader_revalidates_content_hash(tmp_path: Path) -> None:
    approved = _answer(
        "answer-a",
        CalibrationIntent.ROLE,
        tags=("backend",),
        roles=("infra",),
    )
    payload = approved.model_dump(mode="json")
    payload["answer"] = "tampered"
    (tmp_path / "answer.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ExemplarLoadError, match="invalid approved-answer"):
        ExemplarStore.from_json_directory(tmp_path)


def test_json_corpus_loader_rejects_empty_directory(tmp_path: Path) -> None:
    with pytest.raises(ExemplarLoadError, match="no JSON"):
        ExemplarStore.from_json_directory(tmp_path)
