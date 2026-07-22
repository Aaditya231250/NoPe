from __future__ import annotations

import pytest

from nope.candidate.calibration import (
    InterviewResponse,
    ProjectInterview,
    ProjectInterviewField,
    assess_project_interview,
)
from nope.candidate.questionnaire import VerificationStatus

pytestmark = pytest.mark.offline


def test_project_interview_reports_missing_and_unresolved_fields() -> None:
    interview = ProjectInterview(
        project_id="fixture-project",
        project_name="Fixture",
        responses=(
            InterviewResponse(
                field=ProjectInterviewField.PROBLEM,
                answer="A deterministic fixture problem.",
            ),
            InterviewResponse(
                field=ProjectInterviewField.METRICS,
                answer="CONFIRM",
                status=VerificationStatus.CONFIRM_REQUIRED,
            ),
        ),
    )

    assessment = assess_project_interview(interview)

    assert assessment.complete is False
    assert assessment.unresolved_fields == (ProjectInterviewField.METRICS,)
    assert ProjectInterviewField.OWNERSHIP in assessment.missing_fields


def test_project_interview_rejects_duplicate_fields() -> None:
    response = InterviewResponse(field=ProjectInterviewField.PROBLEM, answer="Synthetic")
    with pytest.raises(ValueError, match="unique"):
        ProjectInterview(
            project_id="fixture-project",
            project_name="Fixture",
            responses=(response, response),
        )
