from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from nope.candidate._hashing import canonical_sha256
from nope.contracts.base import Sha256
from nope.contracts.candidate import CalibrationInput, CandidateFact, ProjectCard, ResumeArtifact
from nope.contracts.evidence import SourceEvidence


class DossierValidationError(ValueError):
    """Raised when dossier facts or project claims do not have coherent provenance."""


class DossierNotReadyError(DossierValidationError):
    """Raised when an operator attempts to freeze an unresolved candidate dossier."""


class ProjectProvenance(BaseModel):
    """Fact-level provenance missing from the frozen ProjectCard boundary contract."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    project_id: str = Field(min_length=1)
    field_fact_ids: dict[str, tuple[str, ...]]
    verified_metric_fact_ids: dict[str, str] = Field(default_factory=dict)


class ProjectCardDraft(BaseModel):
    """Explicitly authored card content plus fact IDs for every factual field."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    project_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    one_line_summary: str
    problem: str
    motivation: str
    architecture: tuple[str, ...]
    technologies: tuple[str, ...]
    individual_contribution: tuple[str, ...]
    hard_decisions: tuple[str, ...]
    tradeoffs: tuple[str, ...]
    failures_and_debugging: tuple[str, ...]
    evaluation_method: tuple[str, ...]
    verified_metrics: tuple[str, ...]
    lessons: tuple[str, ...]
    role_relevance_tags: tuple[str, ...]
    field_fact_ids: dict[str, tuple[str, ...]]
    verified_metric_fact_ids: dict[str, str] = Field(default_factory=dict)


class CandidateDossier(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    candidate_release_id: str = Field(min_length=1)
    resume: ResumeArtifact
    calibration: CalibrationInput
    evidence: tuple[SourceEvidence, ...]
    facts: tuple[CandidateFact, ...]
    projects: tuple[ProjectCard, ...]
    project_provenance: tuple[ProjectProvenance, ...]
    dossier_sha256: Sha256
    built_at: AwareDatetime
    frozen: bool


class DossierBuilder:
    """Validate provenance and build deterministic draft or pilot-ready dossier snapshots."""

    def build(
        self,
        *,
        candidate_release_id: str,
        resume: ResumeArtifact,
        calibration: CalibrationInput,
        evidence: tuple[SourceEvidence, ...],
        facts: tuple[CandidateFact, ...],
        projects: tuple[ProjectCard, ...],
        project_provenance: tuple[ProjectProvenance, ...],
        built_at: datetime,
        freeze_for_pilot: bool = False,
    ) -> CandidateDossier:
        if not candidate_release_id.strip():
            raise DossierValidationError("candidate_release_id must not be empty")
        if resume.release_id != candidate_release_id:
            raise DossierValidationError("resume release does not match candidate release")
        _require_aware(built_at)
        self._validate_provenance(evidence, facts, projects, project_provenance)
        if freeze_for_pilot:
            self._assert_ready_for_pilot(calibration)

        payload = {
            "candidate_release_id": candidate_release_id,
            "resume": resume,
            "calibration": calibration,
            "evidence": evidence,
            "facts": facts,
            "projects": projects,
            "project_provenance": project_provenance,
            "frozen": freeze_for_pilot,
        }
        return CandidateDossier(
            candidate_release_id=candidate_release_id,
            resume=resume,
            calibration=calibration,
            evidence=evidence,
            facts=facts,
            projects=projects,
            project_provenance=project_provenance,
            dossier_sha256=canonical_sha256(payload),
            built_at=built_at,
            frozen=freeze_for_pilot,
        )

    def build_project_card(
        self,
        draft: ProjectCardDraft,
        *,
        facts: Mapping[str, CandidateFact],
    ) -> tuple[ProjectCard, ProjectProvenance]:
        """Build a card from operator-authored fields; no prose is inferred or generated."""

        required_field_keys = _content_field_keys(draft)
        missing_keys = sorted(
            key for key in required_field_keys if not draft.field_fact_ids.get(key)
        )
        if missing_keys:
            raise DossierValidationError(
                f"project card fields have no explicit fact provenance: {missing_keys}"
            )
        fact_ids = {
            fact_id
            for field_fact_ids in draft.field_fact_ids.values()
            for fact_id in field_fact_ids
        }
        fact_ids.update(draft.verified_metric_fact_ids.values())
        unknown = sorted(fact_ids.difference(facts))
        if unknown:
            raise DossierValidationError(f"project card references unknown facts: {unknown}")
        source_refs = tuple(
            sorted({source for fact_id in fact_ids for source in facts[fact_id].source_refs})
        )
        card = ProjectCard(
            project_id=draft.project_id,
            name=draft.name,
            one_line_summary=draft.one_line_summary,
            problem=draft.problem,
            motivation=draft.motivation,
            architecture=draft.architecture,
            technologies=draft.technologies,
            individual_contribution=draft.individual_contribution,
            hard_decisions=draft.hard_decisions,
            tradeoffs=draft.tradeoffs,
            failures_and_debugging=draft.failures_and_debugging,
            evaluation_method=draft.evaluation_method,
            verified_metrics=draft.verified_metrics,
            lessons=draft.lessons,
            role_relevance_tags=draft.role_relevance_tags,
            source_refs=source_refs,
        )
        provenance = ProjectProvenance(
            project_id=draft.project_id,
            field_fact_ids=draft.field_fact_ids,
            verified_metric_fact_ids=draft.verified_metric_fact_ids,
        )
        self._validate_project(card, provenance, dict(facts))
        return card, provenance

    def _validate_provenance(
        self,
        evidence: tuple[SourceEvidence, ...],
        facts: tuple[CandidateFact, ...],
        projects: tuple[ProjectCard, ...],
        project_provenance: tuple[ProjectProvenance, ...],
    ) -> None:
        _reject_duplicates("evidence", (item.evidence_id for item in evidence))
        _reject_duplicates("fact", (item.fact_id for item in facts))
        _reject_duplicates("project", (item.project_id for item in projects))
        _reject_duplicates("project provenance", (item.project_id for item in project_provenance))

        evidence_by_id = {item.evidence_id: item for item in evidence}
        facts_by_id = {item.fact_id: item for item in facts}
        provenance_by_project = {item.project_id: item for item in project_provenance}

        for fact in facts:
            if not fact.source_refs:
                raise DossierValidationError(f"fact {fact.fact_id!r} has no source refs")
            missing = sorted(set(fact.source_refs).difference(evidence_by_id))
            if missing:
                raise DossierValidationError(
                    f"fact {fact.fact_id!r} references unknown evidence: {missing}"
                )
            if fact.verified and any(
                evidence_by_id[evidence_id].confidence < fact.confidence
                for evidence_id in fact.source_refs
            ):
                raise DossierValidationError(
                    f"verified fact {fact.fact_id!r} exceeds its source confidence"
                )

        for project in projects:
            provenance = provenance_by_project.get(project.project_id)
            if provenance is None:
                raise DossierValidationError(
                    f"project {project.project_id!r} has no field provenance"
                )
            missing_evidence = sorted(set(project.source_refs).difference(evidence_by_id))
            if not project.source_refs or missing_evidence:
                raise DossierValidationError(
                    f"project {project.project_id!r} has invalid source refs: {missing_evidence}"
                )
            self._validate_project(project, provenance, facts_by_id)

        orphan_provenance = sorted(
            set(provenance_by_project).difference(project.project_id for project in projects)
        )
        if orphan_provenance:
            raise DossierValidationError(
                f"project provenance has no matching card: {orphan_provenance}"
            )

    def _validate_project(
        self,
        project: ProjectCard,
        provenance: ProjectProvenance,
        facts_by_id: dict[str, CandidateFact],
    ) -> None:
        referenced_fact_ids = {
            fact_id
            for fact_ids in provenance.field_fact_ids.values()
            for fact_id in fact_ids
        }
        referenced_fact_ids.update(provenance.verified_metric_fact_ids.values())
        unknown = sorted(referenced_fact_ids.difference(facts_by_id))
        if unknown:
            raise DossierValidationError(
                f"project {project.project_id!r} references unknown facts: {unknown}"
            )
        for metric in project.verified_metrics:
            fact_id = provenance.verified_metric_fact_ids.get(metric)
            if fact_id is None:
                raise DossierValidationError(
                    f"verified metric {metric!r} has no explicit fact provenance"
                )
            fact = facts_by_id[fact_id]
            accepted_phrasings = {fact.claim, *fact.approved_phrasings}
            if not fact.verified or metric not in accepted_phrasings:
                raise DossierValidationError(
                    f"verified metric {metric!r} is not backed by a verified matching fact"
                )

    def _assert_ready_for_pilot(self, calibration: CalibrationInput) -> None:
        if calibration.unresolved_question_ids:
            raise DossierNotReadyError(
                "cannot freeze dossier with unresolved questionnaire IDs: "
                f"{list(calibration.unresolved_question_ids)}"
            )
        if not calibration.confirmed_for_pilot:
            raise DossierNotReadyError("candidate calibration lacks explicit pilot confirmation")


def _reject_duplicates(kind: str, identifiers: Iterable[str]) -> None:
    values = tuple(identifiers)
    duplicates = sorted(value for value, count in Counter(values).items() if count > 1)
    if duplicates:
        raise DossierValidationError(f"duplicate {kind} IDs: {duplicates}")


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise DossierValidationError("built_at must be timezone-aware")


def _content_field_keys(draft: ProjectCardDraft) -> set[str]:
    keys = {
        field_name
        for field_name in ("one_line_summary", "problem", "motivation")
        if getattr(draft, field_name).strip()
    }
    repeated_fields = (
        "architecture",
        "technologies",
        "individual_contribution",
        "hard_decisions",
        "tradeoffs",
        "failures_and_debugging",
        "evaluation_method",
        "lessons",
    )
    for field_name in repeated_fields:
        values = getattr(draft, field_name)
        keys.update(f"{field_name}:{index}" for index, _ in enumerate(values))
    return keys
