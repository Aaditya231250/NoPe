from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from nope.candidate.dossier import (
    DossierBuilder,
    DossierNotReadyError,
    DossierValidationError,
    ProjectCardDraft,
)
from nope.contracts.candidate import CalibrationInput, CandidateFact, ResumeArtifact
from nope.contracts.evidence import SourceEvidence

pytestmark = pytest.mark.offline

SHA_A = "a" * 64
SHA_B = "b" * 64


def _evidence(*, confidence: float = 1.0) -> SourceEvidence:
    return SourceEvidence(
        evidence_id="evidence-project",
        source_kind="synthetic_fixture",
        source_locator="fixture://project-report",
        retrieved_at=datetime(2026, 7, 22, tzinfo=UTC),
        content_sha256=SHA_A,
        supports="fixture project architecture and metric",
        confidence=confidence,
    )


def _fact(*, verified: bool = True, confidence: float = 1.0) -> CandidateFact:
    return CandidateFact(
        fact_id="fact-project",
        category="project",
        claim="Processed 100 synthetic events per second",
        source_refs=("evidence-project",),
        verified=verified,
        confidence=confidence,
        allowed_uses=frozenset({"application"}),
        approved_phrasings=("Processed 100 synthetic events per second",),
        tags=("project:fixture-project", "metric"),
        sensitivity="public_fixture",
    )


def _resume() -> ResumeArtifact:
    return ResumeArtifact(
        absolute_path="/tmp/synthetic-resume.pdf",
        sha256=SHA_B,
        size_bytes=10,
        release_id="candidate-v1",
    )


def _calibration(*, ready: bool, unresolved: tuple[int, ...] = ()) -> CalibrationInput:
    return CalibrationInput(
        source_path="/tmp/synthetic-questionnaire.md",
        source_sha256=SHA_A,
        imported_at=datetime(2026, 7, 22, tzinfo=UTC),
        unresolved_question_ids=unresolved,
        confirmed_for_pilot=ready,
    )


def _project_draft(
    *, metric: str = "Processed 100 synthetic events per second"
) -> ProjectCardDraft:
    return ProjectCardDraft(
        project_id="fixture-project",
        name="Fixture Project",
        one_line_summary="A deterministic event fixture",
        problem="Exercise event processing without a network",
        motivation="Make offline behavior reproducible",
        architecture=("Producer sends events to a local consumer",),
        technologies=("Python",),
        individual_contribution=("Built the fixture",),
        hard_decisions=(),
        tradeoffs=(),
        failures_and_debugging=(),
        evaluation_method=("Counted processed fixture events",),
        verified_metrics=(metric,),
        lessons=(),
        role_relevance_tags=("backend",),
        field_fact_ids={
            "one_line_summary": ("fact-project",),
            "problem": ("fact-project",),
            "motivation": ("fact-project",),
            "architecture:0": ("fact-project",),
            "technologies:0": ("fact-project",),
            "individual_contribution:0": ("fact-project",),
            "evaluation_method:0": ("fact-project",),
        },
        verified_metric_fact_ids={metric: "fact-project"},
    )


def test_build_project_card_requires_fact_provenance_and_verified_metric() -> None:
    builder = DossierBuilder()
    fact = _fact()

    card, provenance = builder.build_project_card(
        _project_draft(),
        facts={fact.fact_id: fact},
    )

    assert card.source_refs == ("evidence-project",)
    assert card.verified_metrics == (fact.claim,)
    assert provenance.verified_metric_fact_ids[fact.claim] == fact.fact_id


def test_project_card_rejects_unverified_or_mismatched_metric() -> None:
    with pytest.raises(DossierValidationError, match="not backed by a verified"):
        DossierBuilder().build_project_card(
            _project_draft(),
            facts={"fact-project": _fact(verified=False)},
        )
    with pytest.raises(DossierValidationError, match="not backed by a verified"):
        DossierBuilder().build_project_card(
            _project_draft(metric="Invented 999x improvement"),
            facts={"fact-project": _fact()},
        )


def test_project_card_rejects_missing_field_provenance() -> None:
    payload = _project_draft().model_dump(mode="python")
    payload["field_fact_ids"].pop("architecture:0")
    draft = ProjectCardDraft(**payload)

    with pytest.raises(DossierValidationError, match="architecture:0"):
        DossierBuilder().build_project_card(draft, facts={"fact-project": _fact()})


def test_dossier_hash_is_content_deterministic_and_freeze_requires_confirmation() -> None:
    builder = DossierBuilder()
    fact = _fact()
    evidence = _evidence()
    card, provenance = builder.build_project_card(
        _project_draft(), facts={fact.fact_id: fact}
    )
    instant = datetime(2026, 7, 22, tzinfo=UTC)
    arguments = {
        "candidate_release_id": "candidate-v1",
        "resume": _resume(),
        "calibration": _calibration(ready=False, unresolved=(59,)),
        "evidence": (evidence,),
        "facts": (fact,),
        "projects": (card,),
        "project_provenance": (provenance,),
    }

    first = builder.build(**arguments, built_at=instant)
    second = builder.build(**arguments, built_at=instant + timedelta(hours=1))

    assert first.dossier_sha256 == second.dossier_sha256
    assert first.frozen is False
    with pytest.raises(DossierNotReadyError, match="unresolved"):
        builder.build(**arguments, built_at=instant, freeze_for_pilot=True)

    arguments["calibration"] = _calibration(ready=False)
    with pytest.raises(DossierNotReadyError, match="explicit pilot confirmation"):
        builder.build(**arguments, built_at=instant, freeze_for_pilot=True)

    arguments["calibration"] = _calibration(ready=True)
    frozen = builder.build(**arguments, built_at=instant, freeze_for_pilot=True)
    assert frozen.frozen is True
    assert frozen.dossier_sha256 != first.dossier_sha256


def test_verified_fact_cannot_exceed_source_confidence() -> None:
    with pytest.raises(DossierValidationError, match="exceeds its source confidence"):
        DossierBuilder().build(
            candidate_release_id="candidate-v1",
            resume=_resume(),
            calibration=_calibration(ready=False),
            evidence=(_evidence(confidence=0.8),),
            facts=(_fact(confidence=0.9),),
            projects=(),
            project_provenance=(),
            built_at=datetime.now(UTC),
        )


def test_unverified_fact_is_retained_but_not_promoted() -> None:
    dossier = DossierBuilder().build(
        candidate_release_id="candidate-v1",
        resume=_resume(),
        calibration=_calibration(ready=False),
        evidence=(_evidence(confidence=0.2),),
        facts=(_fact(verified=False, confidence=0.9),),
        projects=(),
        project_provenance=(),
        built_at=datetime.now(UTC),
    )
    assert dossier.facts[0].verified is False
