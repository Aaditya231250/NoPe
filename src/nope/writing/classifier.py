from __future__ import annotations

import re

from nope.writing.models import ClassifiedQuestion, QuestionCategory, WritingQuestion

_SENSITIVE = re.compile(
    r"\b(?:work authori[sz]ation|sponsor(?:ship)?|citizen(?:ship)?|clearance|"
    r"race|ethnic(?:ity)?|gender|disability|veteran|demographic|salary|"
    r"compensation|legal attestation)\b",
    re.IGNORECASE,
)
_PROFILE = re.compile(
    r"\b(?:full name|email|phone|address|school|university|graduat(?:e|ion)|cgpa|gpa)\b",
    re.IGNORECASE,
)
_COMPANY = re.compile(
    r"\b(?:why (?:us|this company|do you want)|our (?:company|product|mission)|"
    r"this (?:role|company)|interested in (?:us|the role))\b",
    re.IGNORECASE,
)
_PROJECT = re.compile(
    r"\b(?:project|built|build|designed|technical challenge|difficult problem|"
    r"debug|trade-?off|architecture)\b",
    re.IGNORECASE,
)
_ROLE = re.compile(
    r"\b(?:experience|background|skills?|qualified|fit for|distributed systems|"
    r"infrastructure|machine learning|backend)\b",
    re.IGNORECASE,
)


class QuestionClassifier:
    """Deterministic taxonomy; sensitive/profile values never go to the prose model."""

    def classify(self, question: WritingQuestion) -> ClassifiedQuestion:
        text = f"{question.label}\n{question.help_text or ''}".strip()
        if _SENSITIVE.search(text):
            return ClassifiedQuestion(
                category=QuestionCategory.UNKNOWN_SENSITIVE,
                intent="sensitive_policy_value",
                model_allowed=False,
                sensitive=True,
                rationale="sensitive or legal values must come from frozen autonomy policy",
            )
        if _PROFILE.search(text):
            return ClassifiedQuestion(
                category=QuestionCategory.IMMUTABLE_PROFILE,
                intent="immutable_profile_value",
                model_allowed=False,
                sensitive=False,
                rationale="immutable profile values must come from verified candidate facts",
            )
        names_company = bool(
            question.company_name
            and question.company_name.casefold() in text.casefold()
            and re.search(r"\b(?:why|interested|motivation|join|work)\b", text, re.IGNORECASE)
        )
        if names_company or _COMPANY.search(text):
            return ClassifiedQuestion(
                category=QuestionCategory.COMPANY_SPECIFIC,
                intent="company_role_motivation",
                model_allowed=True,
                sensitive=False,
                rationale="question requests company- or role-specific motivation",
            )
        if _PROJECT.search(text):
            return ClassifiedQuestion(
                category=QuestionCategory.REUSABLE_PROJECT,
                intent="project_experience",
                model_allowed=True,
                sensitive=False,
                rationale="question requests a grounded project or engineering example",
            )
        if _ROLE.search(text):
            return ClassifiedQuestion(
                category=QuestionCategory.REUSABLE_ROLE_FAMILY,
                intent="role_family_experience",
                model_allowed=True,
                sensitive=False,
                rationale="question requests relevant background for a role family",
            )
        return ClassifiedQuestion(
            category=QuestionCategory.OPEN_ENDED,
            intent="open_ended",
            model_allowed=True,
            sensitive=False,
            rationale="open-ended prose question with no sensitive or profile marker",
        )
