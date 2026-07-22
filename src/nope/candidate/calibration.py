from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from nope.candidate.questionnaire import VerificationStatus


class ProjectInterviewField(StrEnum):
    PROBLEM = "problem"
    MOTIVATION = "motivation"
    OWNERSHIP = "ownership"
    ARCHITECTURE = "architecture"
    HARD_DECISION = "hard_decision"
    TRADEOFF = "tradeoff"
    FAILURE = "failure"
    EVALUATION = "evaluation"
    METRICS = "metrics"
    LESSONS = "lessons"


class InterviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    field: ProjectInterviewField
    answer: str
    status: VerificationStatus = VerificationStatus.UNVERIFIED_INPUT
    source_refs: tuple[str, ...] = ()
    verified_fact_ids: tuple[str, ...] = ()


class ProjectInterview(BaseModel):
    """Structured input for a project card; it does not confer verification."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    project_id: str = Field(min_length=1)
    project_name: str = Field(min_length=1)
    responses: tuple[InterviewResponse, ...]

    @model_validator(mode="after")
    def responses_are_unique(self) -> ProjectInterview:
        fields = [response.field for response in self.responses]
        if len(fields) != len(set(fields)):
            raise ValueError("project interview fields must be unique")
        return self


class ProjectInterviewAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    project_id: str
    complete: bool
    missing_fields: tuple[ProjectInterviewField, ...]
    unresolved_fields: tuple[ProjectInterviewField, ...]


def assess_project_interview(interview: ProjectInterview) -> ProjectInterviewAssessment:
    by_field: Mapping[ProjectInterviewField, InterviewResponse] = {
        response.field: response for response in interview.responses
    }
    missing = tuple(field for field in ProjectInterviewField if field not in by_field)
    unresolved = tuple(
        field
        for field, response in by_field.items()
        if not response.answer.strip()
        or response.status is not VerificationStatus.UNVERIFIED_INPUT
    )
    return ProjectInterviewAssessment(
        project_id=interview.project_id,
        complete=not missing and not unresolved,
        missing_fields=missing,
        unresolved_fields=unresolved,
    )
